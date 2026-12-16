"""Passive RTU observation. No transport or GUI dependencies, no transmit capability."""
from collections import Counter, deque
from dataclasses import dataclass, field, asdict
import csv
import io
import threading
import time
from .crc16 import valid
from .modbus_rtu import parse_response, ProtocolError, ExceptionResponse

SUPPORTED = (1, 2, 3, 4, 5, 6, 15, 16)

def shapes(b):
    """All structurally possible interpretations; CRC is checked by the framer."""
    if len(b) < 5 or b[0] > 247:
        return []
    fc = b[1]
    if fc & 128:
        return ['exception'] if fc & 127 in SUPPORTED and len(b) == 5 else []
    if fc not in SUPPORTED:
        return []
    out = []
    if fc in (1, 2, 3, 4):
        if len(b) == 8:
            a, n = int.from_bytes(b[2:4], 'big'), int.from_bytes(b[4:6], 'big')
            if 1 <= n <= (2000 if fc < 3 else 125) and a + n <= 65536:
                out.append('request')
        if 1 <= b[2] <= 250 and len(b) == b[2] + 5 and (fc < 3 or b[2] % 2 == 0):
            out.append('response')
    elif fc in (5, 6):
        if len(b) == 8 and (fc == 6 or b[4:6] in (b'\x00\x00', b'\xff\x00')):
            out.extend(('request', 'response'))
    else:
        if len(b) >= 9:
            a, n = int.from_bytes(b[2:4], 'big'), int.from_bytes(b[4:6], 'big')
            bc = (n + 7) // 8 if fc == 15 else n * 2
            if 1 <= n <= (1968 if fc == 15 else 123) and a + n <= 65536 and b[6] == bc and len(b) == 9 + bc:
                out.append('request')
        if len(b) == 8:
            a, n = int.from_bytes(b[2:4], 'big'), int.from_bytes(b[4:6], 'big')
            if 1 <= n <= (1968 if fc == 15 else 123) and a + n <= 65536:
                out.append('response')
    return out

def lengths(b):
    if len(b) < 2 or b[0] > 247:
        return []
    fc = b[1]
    if fc & 128:
        return [5] if fc & 127 in SUPPORTED else []
    if fc in (1, 2, 3, 4):
        return sorted(set([8] + ([5 + b[2]] if len(b) > 2 and 1 <= b[2] <= 250 else [])))
    if fc in (5, 6):
        return [8]
    if fc in (15, 16):
        return sorted(set([8] + ([9 + b[6]] if len(b) >= 7 else [])))
    return []

@dataclass
class Frame:
    id: int
    start: float
    end: float
    wall: float
    raw: bytes
    kind: str
    crc: bool
    reason: str = ''
    transaction: int | None = None
    crc_state: str = ''

@dataclass
class Transaction:
    id: int
    request: Frame
    sid: int
    fc: int
    address: int
    quantity: int
    status: str = 'awaiting'
    response: Frame | None = None
    latency_ms: float | None = None
    values: list = field(default_factory=list)
    note: str = ''

class MonitorEngine:
    def __init__(self, baud=9600, bits=8, parity='N', stops=1, wait=.1,
                 capacity=2000, pending_limit=256, buffer_limit=2048, usb_tolerance=.06):
        if baud <= 0 or wait <= 0 or capacity < 1 or pending_limit < 1 or buffer_limit < 256:
            raise ValueError('Invalid monitor settings')
        self.char_time = (1 + bits + (parity != 'N') + stops) / baud
        self.rtu_gap = max(3.5 * self.char_time, .00175 if baud > 19200 else 0)
        self.gap = max(self.rtu_gap, usb_tolerance)
        self.wait = wait
        self.capacity, self.pending_limit, self.buffer_limit = capacity, pending_limit, buffer_limit
        self.frames = deque(maxlen=capacity)
        self.transactions = deque(maxlen=capacity)
        self.pending = deque()
        self.recent = deque(maxlen=pending_limit)
        self.buffer = bytearray()
        # One host receipt timestamp per buffered byte; bounded with the RX buffer.
        self.received_at = []
        self.first = self.last = None
        self.lock = threading.RLock()
        self.stats = Counter()
        self.revision = self.sequence = self.tx_sequence = 0
        self.duration_sum = 0.
        self.duration_count = 0
        self.duration_min = self.duration_max = self.duration_last = None
        self.closed = False

    def _record(self, raw, start, end, kind, reason=''):
        self.sequence += 1
        f = Frame(self.sequence, start, end, time.time(), raw, kind, valid(raw), reason)
        f.crc_state = 'OK' if f.crc else ('BAD' if shapes(raw) else 'UNVERIFIED')
        if len(self.frames) == self.frames.maxlen:
            self.stats['evicted_frames'] += 1
        self.frames.append(f)
        self.stats['frames'] += 1
        if not f.crc:
            self.stats['crc_errors' if f.crc_state == 'BAD' else 'incomplete_or_unknown'] += 1
        self.revision += 1
        return f

    @staticmethod
    def _matches(tx, frame):
        if tx.sid == 0 or tx.sid != frame.raw[0]:
            return False
        try:
            parse_response(frame.raw, tx.request.raw)
            return True
        except ExceptionResponse:
            return True
        except (ProtocolError, ValueError, IndexError):
            return False

    def _consume(self, raw, start, end):
        options = shapes(raw)
        f = self._record(raw, start, end, 'unknown')
        if not options:
            f.reason = 'CRC valid but unsupported or malformed structure'
            return
        if 'request' not in options and any(k in options for k in ('response','exception')):
            self.stats['response_frames'] += 1
        matches = [t for t in self.pending if self._matches(t, f)] if any(k in options for k in ('response', 'exception')) else []
        late = [t for t in self.recent if end - t.request.end <= max(1., self.wait * 10) and self._matches(t, f)]
        if matches and (len(matches) > 1 or late):
            f.kind = 'ambiguous'
            f.reason = 'Multiple possible requests or indistinguishable delayed response'
            self.stats['ambiguous'] += 1
            return
        if len(matches) == 1:
            tx = matches[0]
            self.pending.remove(tx)
            tx.response = f
            f.transaction = tx.id
            ambiguous = 'request' in options
            f.kind = 'ambiguous' if ambiguous else ('exception' if 'exception' in options else 'response')
            tx.status = 'observed ambiguous' if ambiguous else ('exception' if f.kind == 'exception' else 'observed')
            delta = f.start - tx.request.end
            tx.latency_ms = delta * 1000 if delta > 0 else None
            if ambiguous:
                tx.note = f.reason = 'Context suggests response; echo/repeated request cannot be excluded'
                self.stats['ambiguous'] += 1
            if f.kind == 'exception':
                tx.note = 'Exception code %d' % raw[2]
                self.stats['exceptions'] += 1
            elif tx.fc in (1, 2, 3, 4):
                tx.values = parse_response(raw, tx.request.raw)
            elif tx.fc == 6:
                tx.values = [int.from_bytes(raw[4:6], 'big')]
            self.stats['responses'] += 1
            ms = tx.latency_ms
            self.duration_last = ms
            if ms is None:
                self.stats['unmeasurable_timing'] += 1
                tx.note += '; Host receive batches overlap; USB buffering prevents accurate response timing'
            else:
                self.duration_sum += ms
                self.duration_count += 1
                self.duration_min = ms if self.duration_min is None else min(ms, self.duration_min)
                self.duration_max = ms if self.duration_max is None else max(ms, self.duration_max)
            return
        if late and 'request' not in options:
            f.kind = 'orphan'
            f.reason = 'Late response; prior request exceeded observation window; association not certain'
            self.stats['late'] += 1
            self.stats['orphans'] += 1
            return
        if 'request' in options:
            self.tx_sequence += 1
            fc = raw[1]
            tx = Transaction(self.tx_sequence, f, raw[0], fc, int.from_bytes(raw[2:4], 'big'),
                             int.from_bytes(raw[4:6], 'big') if fc not in (5, 6) else 1)
            if fc == 16:
                tx.values=[int.from_bytes(raw[i:i+2],'big') for i in range(7,len(raw)-2,2)]
            elif fc == 15:
                tx.values=[(raw[7+i//8]>>(i%8))&1 for i in range(tx.quantity)]
            elif fc in (5,6):
                tx.values=[int.from_bytes(raw[4:6],'big') if fc==6 else int(raw[4:6]==b'\xff\x00')]
            if len(self.transactions) == self.transactions.maxlen:
                self.stats['evicted_transactions'] += 1
            self.transactions.append(tx)
            f.transaction = tx.id
            self.stats['requests'] += 1
            if raw[0] == 0:
                f.kind = 'request'
                tx.status = 'broadcast'
                tx.note = 'No response expected; read broadcasts are nonstandard' if fc < 5 else 'No response expected'
                self.stats['broadcasts'] += 1
            else:
                f.kind = 'ambiguous' if len(options) > 1 else 'request'
                if len(options) > 1:
                    tx.note = f.reason = 'Tentative request; request and response are structurally identical/ambiguous'
                    self.stats['ambiguous'] += 1
                if len(self.pending) >= self.pending_limit:
                    old = self.pending.popleft()
                    old.status = 'tracking capacity exceeded'
                    self.stats['tracking_dropped'] += 1
                self.pending.append(tx)
        else:
            f.kind = 'exception' if 'exception' in options else 'orphan'
            f.reason = 'No unique observed request; register address unknown'
            self.stats['orphans'] += 1
            if f.kind == 'exception':
                self.stats['exceptions'] += 1

    def _drain(self, now):
        while self.buffer:
            found = None
            # Search valid protocol lengths, not USB read boundaries. Prefix noise is retained.
            for offset in range(len(self.buffer)):
                b = self.buffer[offset:]
                candidates = [n for n in lengths(b) if n <= len(b) and valid(b[:n]) and shapes(b[:n])]
                if candidates:
                    found = offset, candidates
                    break
            if found is None:
                return
            offset, ns = found
            if offset:
                self._record(bytes(self.buffer[:offset]), self.first, now, 'unknown', 'Noise or damaged prefix before valid frame')
                del self.buffer[:offset]
                del self.received_at[:offset]
                self.first = self.received_at[0]
            if len(ns) != 1:
                n = max(ns)
                self._record(bytes(self.buffer[:n]), self.first, now, 'ambiguous', 'Multiple CRC-valid frame lengths')
            else:
                n = ns[0]
                self._consume(bytes(self.buffer[:n]), self.received_at[0], self.received_at[n-1])
            del self.buffer[:n]
            del self.received_at[:n]
            self.first = self.received_at[0] if self.buffer else None

    def _expire(self, now):
        for tx in list(self.pending):
            if now - tx.request.end > self.wait:
                self.pending.remove(tx)
                tx.status = 'not observed'
                tx.note += '; no response captured within observation window (not proof of master timeout)'
                self.recent.append(tx)
                self.stats['not_observed'] += 1
                self.revision += 1

    def feed(self, data, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            if self.closed:
                return
            self._expire(now)
            if self.buffer and self.last is not None and now - self.last >= self.gap:
                self._flush(now, 'Inter-frame idle: incomplete, unsupported or CRC-invalid data')
            for pos in range(0, len(data), 256):
                chunk = data[pos:pos + 256]
                if not self.buffer:
                    self.first = now
                self.buffer.extend(chunk)
                self.received_at.extend([now] * len(chunk))
                self.last = now
                self.stats['rx_bytes'] += len(chunk)
                self._drain(now)
                if len(self.buffer) >= self.buffer_limit:
                    self._flush(now, 'Receive buffer limit; raw bytes retained within bounded history')

    def _flush(self, now, reason):
        if self.buffer:
            raw = bytes(self.buffer)
            self._record(raw, self.first, now, 'unknown', reason)
            self.buffer.clear(); self.received_at.clear()
            self.first = None

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            self._expire(now)
            if self.buffer and self.last is not None and now - self.last >= self.gap:
                self._flush(now, 'Idle boundary: incomplete, unsupported or CRC-invalid data')

    def finish(self, reason='stopped', now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            self._flush(now, reason)
            for tx in self.pending:
                tx.status = reason
            self.pending.clear()
            self.closed = True
            self.revision += 1

    def clear(self):
        with self.lock:
            self.frames.clear(); self.transactions.clear(); self.pending.clear(); self.recent.clear()
            self.buffer.clear(); self.received_at.clear(); self.first = self.last = None; self.stats.clear()
            self.duration_sum = 0.; self.duration_count = 0
            self.duration_last = self.duration_min = self.duration_max = None
            self.revision += 1

    def snapshot(self):
        with self.lock:
            times = dict(last=self.duration_last, average=self.duration_sum / self.duration_count if self.duration_count else None,
                         minimum=self.duration_min, maximum=self.duration_max)
            return self.revision, [asdict(f) for f in self.frames], [asdict(t) for t in self.transactions], dict(self.stats), times


def select_records(records, sid='', fc='', direction='', status=''):
    return [r for r in records if
            (sid == '' or (r.get('sid', r.get('raw', b'\0')[0] if r.get('raw') else None) == int(sid))) and
            (fc == '' or (r.get('fc', r.get('raw', b'\0\0')[1] & 127 if len(r.get('raw', b'')) > 1 else None) == int(fc))) and
            (not direction or r.get('kind') == direction or ('request' in r and
             (r['request']['kind'] == direction or r.get('response') and r['response']['kind'] == direction))) and
            (not status or r.get('status') == status)]


def export_records(frames, transactions, csv_mode=True):
    out = io.StringIO(newline='')
    rows = [['record', 'time_host', 'direction/status', 'sid', 'fc', 'address_zero_based', 'quantity', 'hex', 'length', 'crc', 'latency_host_ms', 'reason']]
    for f in frames:
        b = f['raw']
        rows.append(['frame', f['wall'], f['kind'], b[0] if b else '', b[1] if len(b)>1 else '', '', '', b.hex(' ').upper(), len(b), f['crc_state'], '', f['reason']])
    for t in transactions:
        rows.append(['transaction', t['request']['wall'], t['status'], t['sid'], t['fc'], t['address'], t['quantity'], t['request']['raw'].hex(' ').upper(), '', '', t['latency_ms'], t['note']])
    if csv_mode:
        csv.writer(out).writerows(rows)
    else:
        out.write('\n'.join('\t'.join(map(str, row)) for row in rows))
    return out.getvalue()
