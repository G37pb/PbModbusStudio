import ast
import csv
import io
import queue
import threading
import time
import unittest
from unittest.mock import patch
from core.bus_monitor import MonitorEngine, shapes, select_records, export_records
from core.passive_serial import PassiveSerial
from core.numbers import parse_int
from core.modbus_rtu import request
from core.crc16 import seal, valid
from core.slave import SlaveBank, Device
from core.master import Master

class EngineTests(unittest.TestCase):
    def pair(self,fc=3,address=4096,n=3):
        req=request(7,fc,address,1 if fc in (5,6) else n,values=[1,0,1] if fc==15 else [123,456,789] if fc==16 else [1] if fc in (5,6) else None)
        bank=SlaveBank();bank.devices={7:Device()}
        return req,bank.handle(req)[0]
    def test_all_supported_functions(self):
        for fc in (1,2,3,4,5,6,15,16):
            with self.subTest(fc=fc):
                req,res=self.pair(fc)
                m=MonitorEngine();m.feed(req,1);m.feed(res,1.01)
                tx=m.transactions[-1]
                self.assertIn(tx.status,('observed','observed ambiguous'))
                self.assertEqual(tx.fc,fc);self.assertAlmostEqual(tx.latency_ms,10)
    def test_read_multi_registers_and_values(self):
        req=request(7,3,4096,3);res=seal(bytes.fromhex('07 03 06 12 34 FF FF 80 00'))
        m=MonitorEngine();m.feed(req,1);m.feed(res,1.025)
        self.assertEqual(m.transactions[0].values,[0x1234,65535,32768]);self.assertEqual(m.transactions[0].address,4096)
    def test_multi_write_echo(self):
        req,res=self.pair(16);m=MonitorEngine();m.feed(req,1);m.feed(res,1.02)
        self.assertEqual(m.transactions[0].status,'observed');self.assertEqual(m.transactions[0].quantity,3)
    def test_exception(self):
        req,_=self.pair();m=MonitorEngine();m.feed(req,1);m.feed(seal(bytes([7,0x83,2])),1.01)
        self.assertEqual(m.transactions[0].status,'exception');self.assertEqual(m.stats['exceptions'],1)
    def test_single_write_no_forced_direction(self):
        for fc in (5,6):
            req,res=self.pair(fc);m=MonitorEngine();m.feed(req,1)
            self.assertEqual(m.frames[-1].kind,'ambiguous')
            m.feed(res,1.01);self.assertEqual(m.frames[-1].kind,'ambiguous')
            self.assertIn('echo',m.transactions[-1].note)
    def test_read_bit_frame_structural_ambiguity(self):
        # 8-byte read request with byte 2 == 3 also fits a bit-read response.
        b=seal(bytes.fromhex('07 01 03 00 00 08'));self.assertEqual(set(shapes(b)),{'request','response'})
        m=MonitorEngine();m.feed(b,1);self.assertEqual(m.frames[-1].kind,'ambiguous')
    def test_broadcast_no_observation_timeout(self):
        for fc in (3,5,6,15,16):
            req,_=self.pair(fc);req=seal(b'\x00'+req[1:-2])
            m=MonitorEngine();m.feed(req,1);m.tick(5)
            self.assertEqual(m.transactions[-1].status,'broadcast');self.assertEqual(m.stats['not_observed'],0)
    def test_timeout_and_late_response(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.tick(1.101)
        self.assertEqual(m.transactions[-1].status,'not observed')
        m.feed(res,1.2);self.assertEqual(m.frames[-1].kind,'orphan');self.assertEqual(m.stats['late'],1)
        self.assertIsNone(m.transactions[-1].response)
    def test_late_response_vs_repeated_request_is_ambiguous(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.tick(1.11);m.feed(req,1.12);m.feed(res,1.13)
        self.assertEqual(m.frames[-1].kind,'ambiguous');self.assertEqual(m.transactions[-1].status,'awaiting')
    def test_two_read_requests_same_length_no_address_guess(self):
        a,res=self.pair();b=request(7,3,5000,3);m=MonitorEngine();m.feed(a,1);m.feed(b,1.01);m.feed(res,1.02)
        self.assertEqual(m.frames[-1].kind,'ambiguous');self.assertTrue(all(t.response is None for t in m.transactions))
    def test_wrong_sid_function_byte_count_and_write_echo(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1)
        for raw in (seal(bytes([8])+res[1:-2]),seal(bytes([7,4])+res[2:-2]),seal(bytes.fromhex('07 03 02 00 01'))):m.feed(raw,1.01)
        self.assertEqual(m.transactions[0].status,'awaiting');self.assertEqual(m.stats['orphans'],3)
        req,res=self.pair(16);m=MonitorEngine();m.feed(req,1);m.feed(seal(bytes.fromhex('07 10 10 01 00 03')),1.01)
        self.assertIsNone(m.transactions[0].response)
    def test_orphan_read_response_address_unknown(self):
        _,res=self.pair();m=MonitorEngine();m.feed(res,1)
        self.assertEqual(m.frames[-1].kind,'orphan');self.assertFalse(m.transactions)
    def test_fragment_every_byte_and_coalesced_frames(self):
        req,res=self.pair()
        for split in range(1,len(res)):
            m=MonitorEngine();m.feed(req,1);m.feed(res[:split],1.01);m.feed(res[split:],1.015)
            self.assertEqual(m.transactions[-1].status,'observed')
        m=MonitorEngine();m.feed(req+res+req+res,1)
        self.assertEqual(len(m.frames),4);self.assertEqual(m.stats['responses'],2)
    def test_corrupt_incomplete_unknown_preserved(self):
        req,res=self.pair();bad=req[:-1]+bytes([req[-1]^1]);m=MonitorEngine(usb_tolerance=.02)
        m.feed(bad,1);m.tick(1.03);m.feed(req[:3],1.04);m.tick(1.07)
        self.assertEqual(b''.join(f.raw for f in m.frames),bad+req[:3]);self.assertEqual(m.stats['crc_errors'],1)
        m.feed(seal(bytes.fromhex('07 41 00 01')),2);m.tick(2.03)
        self.assertEqual(m.frames[-1].kind,'unknown');self.assertTrue(m.frames[-1].crc)
    def test_noise_then_valid_frame_no_loss(self):
        req,res=self.pair();m=MonitorEngine();m.feed(b'\xff\xfe'+req+res,1)
        self.assertEqual(b''.join(f.raw for f in m.frames),b'\xff\xfe'+req+res)
        self.assertEqual(m.transactions[0].status,'observed')
    def test_character_timing_and_usb_tolerance(self):
        m=MonitorEngine(baud=9600,bits=8,parity='E',stops=1)
        self.assertAlmostEqual(m.rtu_gap,3.5*11/9600);self.assertGreaterEqual(m.gap,.02)
        slow=MonitorEngine(baud=300);self.assertGreater(slow.gap,.02)
    def test_wait_config_and_stop(self):
        req,_=self.pair();m=MonitorEngine(wait=.2);m.feed(req,1);m.tick(1.15)
        self.assertEqual(m.transactions[0].status,'awaiting');m.finish();self.assertEqual(m.transactions[0].status,'stopped')
        m.feed(req,3);self.assertEqual(len(m.transactions),1)
    def test_clear_resets_pending_and_stats(self):
        req,_=self.pair();m=MonitorEngine();m.feed(req,1);m.clear();m.tick(4)
        self.assertFalse(m.frames);self.assertFalse(m.transactions);self.assertFalse(m.stats)
    def test_bounded_long_run(self):
        req,res=self.pair();m=MonitorEngine(capacity=12,pending_limit=5,buffer_limit=256)
        for i in range(1000):m.feed(req+res,1+i*.001)
        self.assertEqual(len(m.frames),12);self.assertEqual(len(m.transactions),12);self.assertLessEqual(len(m.pending),5)
        m.feed(b'\xff'*5000,3);self.assertLess(len(m.buffer),256);self.assertGreater(m.stats['evicted_frames'],0)
    def test_pending_limit_distinct_from_timeout(self):
        req,_=self.pair();m=MonitorEngine(pending_limit=2)
        for i in range(4):m.feed(req,1+i*.001)
        self.assertEqual(len(m.pending),2);self.assertEqual(m.stats['tracking_dropped'],2);self.assertEqual(m.stats['not_observed'],0)
    def test_filter_and_exports(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.feed(res,1.01)
        _,frames,tx,_,_=m.snapshot()
        self.assertEqual(len(select_records(frames,sid='7',fc='3',direction='request')),1)
        self.assertEqual(len(select_records(tx,status='observed')),1)
        self.assertFalse(select_records(tx,sid='8'))
        rows=list(csv.reader(io.StringIO(export_records(frames,tx))))
        self.assertEqual(len(rows),4);self.assertIn('4096',rows[-1]);self.assertIn('record\t',export_records(frames,tx,False))

class SpySerial:
    instances=[]
    def __init__(self,**kwargs):
        self.options=kwargs;self.incoming=queue.Queue();self.calls=[];self.port=kwargs.get('port');self.closed=False
        self.instances.append(self)
    @property
    def in_waiting(self):return 256 if not self.incoming.empty() else 0
    def open(self):self.calls.append('open')
    def read(self,n):
        if self.closed:raise OSError('Disconnected')
        try:return self.incoming.get(timeout=.002)
        except queue.Empty:return b''
    def close(self):self.closed=True;self.calls.append('close')
    def write(self,data):self.calls.append('WRITE');raise AssertionError('Monitor transmitted!')
    def flush(self):raise AssertionError('Monitor flush!')
    def reset_input_buffer(self):raise AssertionError('Monitor discarded input!')
    def send_break(self,*a):raise AssertionError('Monitor BREAK!')
    def setRTS(self,*a):raise AssertionError('Monitor control line!')
    def setDTR(self,*a):raise AssertionError('Monitor control line!')

class TransportTests(unittest.TestCase):
    def test_no_write_capability_and_no_control_operations(self):
        s=PassiveSerial('FAKE',factory=SpySerial);p=SpySerial.instances[-1]
        self.assertFalse(hasattr(s,'write'));self.assertFalse(hasattr(s,'serial'));self.assertEqual(s.tx_bytes,0)
        p.incoming.put(b'abc');self.assertEqual(s.read(),b'abc');s.close();s.close()
        self.assertEqual(p.calls,['open','close']);self.assertFalse(p.options['xonxoff']);self.assertFalse(p.options['rtscts'])
    def test_open_failure_closes_endpoint(self):
        class Broken(SpySerial):
            def open(self):raise OSError('Open failed')
        with self.assertRaises(OSError):PassiveSerial('FAKE',factory=Broken)
        self.assertTrue(Broken.instances[-1].closed)
    def test_master_cancel_before_send(self):
        class T:
            def write(self,data):raise AssertionError('Cancelled transaction transmitted')
        with self.assertRaises(ValueError):Master(T(),cancelled=lambda:True).transact(request(7,3,0,1))
    def test_integer_rules(self):
        for text in ('3','03','0x03','0X03','003'):self.assertEqual(parse_int(text),3)
        for text in ('10','010'):self.assertEqual(parse_int(text),10)
        self.assertEqual(parse_int('0x10'),16);self.assertEqual(parse_int('-0003'),-3)
        for text in ('','0F','3.0','0o3'):
            with self.assertRaises(ValueError):parse_int(text)

class UITests(unittest.TestCase):
    def wait(self,app,predicate,seconds=2):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            app.update()
            if predicate():return
            time.sleep(.005)
        self.fail('UI operation did not complete')
    def make(self):
        from ui.sakura import App
        a=App();a.withdraw();return a
    def finish(self,a):
        a.close()
        until=time.monotonic()+.25
        while time.monotonic()<until:
            try:a.update()
            except Exception:break
            time.sleep(.005)
    def test_monitor_lifecycle_zero_send_and_queued_jobs(self):
        with patch('core.passive_serial.serial.Serial',SpySerial),patch('ui.sakura.messagebox.showerror'):
            a=self.make()
            try:
                a.add_virtual(7);a.bank.devices[7].online=True
                a.select_page(4);a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.start_monitor()
                self.wait(a,lambda:a.transport is not None and not a.pending)
                self.assertEqual(a.mode,2);self.assertIsNone(a.controller)
                spy=SpySerial.instances[-1];req,res=EngineTests().pair()
                spy.incoming.put(req+res)
                self.wait(a,lambda:a.bus_engine.stats['responses']==1)
                with self.assertRaises(ValueError):a.enqueue(req,4096)
                a.jobs.put(('request',(req,4096,.01,0,'UINT16','ABCD',1,'')))
                with patch('ui.sakura.messagebox.showerror'):a.start_poll()
                self.assertFalse(a.poll)
                a.select_page(2);a.select_page(3)
                self.assertEqual(a.mode,2);self.assertNotIn('WRITE',spy.calls)
                a.pause_monitor();spy.incoming.put(req+res)
                self.wait(a,lambda:a.bus_engine.stats['responses']==2)
                a.pause_monitor();a.bus_revision=-1;a.refresh_monitor()
                self.assertTrue(a.bus_frames.get_children())
                a.select_page(0);self.wait(a,lambda:a.transport is None and not a.pending)
                self.assertTrue(spy.closed);self.assertNotIn('WRITE',spy.calls)
                a.select_page(4);a.start_monitor();self.wait(a,lambda:a.transport is not None and not a.pending)
                spy2=SpySerial.instances[-1];self.assertIsNot(spy,spy2)
                a.stop_monitor();self.wait(a,lambda:a.transport is None and not a.pending)
                self.assertEqual(a.bus_engine.stats.get('rx_bytes',0),0);self.assertNotIn('WRITE',spy2.calls)
            finally:self.finish(a)
    def test_switch_from_master_with_pending_poll_jobs(self):
        with patch('core.passive_serial.serial.Serial',SpySerial):
            a=self.make()
            try:
                a.connect();self.wait(a,lambda:a.transport is not None and not a.pending)
                a.start_poll();a.select_page(4)
                self.wait(a,lambda:a.transport is None and not a.pending)
                self.assertFalse(a.poll)
                a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.start_monitor()
                self.wait(a,lambda:a.transport is not None and not a.pending)
                self.assertEqual(a.mode,2);self.assertNotIn('WRITE',SpySerial.instances[-1].calls)
            finally:self.finish(a)
    def test_disconnection_and_exit_close_monitor(self):
        with patch('core.passive_serial.serial.Serial',SpySerial):
            a=self.make()
            try:
                a.select_page(4);a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.start_monitor()
                self.wait(a,lambda:a.transport is not None and not a.pending)
                spy=SpySerial.instances[-1];spy.closed=True
                self.wait(a,lambda:a.transport is None)
                self.assertTrue(a.bus_engine.closed)
            finally:self.finish(a)
    def test_master_03_params_and_bad_input_not_serial_error(self):
        with patch('core.serial_transport.serial.Serial',side_effect=AssertionError('Real COM forbidden')):
            a=self.make()
            try:
                for value in ('3','03','0x03'):
                    a.fc.set(value);self.assertEqual(a.params()[1],3)
                a.fc.set('oops')
                with patch('ui.main_window.messagebox.showerror') as error:a.execute();self.assertTrue(error.called)
                self.assertIsNone(a.transport);self.assertTrue(a.jobs.empty())
            finally:self.finish(a)
