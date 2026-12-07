import struct
from .crc16 import seal, valid

FUNCTIONS = {1:'读取线圈',2:'读取离散输入',3:'读取保持寄存器',4:'读取输入寄存器',5:'写单线圈',6:'写单寄存器',15:'写多线圈',16:'写多寄存器'}
EXCEPTIONS = {1:'非法功能',2:'非法数据地址',3:'非法数据值',4:'从站设备故障',6:'从站忙'}
class ProtocolError(ValueError): pass
class CRCError(ProtocolError): pass
class ExceptionResponse(ProtocolError): pass

def request(sid, fc, address, quantity=1, values=None):
    if not 1 <= sid <= 247 or fc not in FUNCTIONS or not 0 <= address <= 65535:
        raise ValueError('地址或功能码超出范围')
    values = list(values or [])
    limit = {1:2000,2:2000,3:125,4:125,15:1968,16:123}.get(fc,1)
    n = len(values) if fc in (15,16) else quantity
    if not 1 <= n <= limit or address+n > 65536: raise ValueError('数量或地址范围无效')
    head = struct.pack('>BBH',sid,fc,address)
    if fc in (1,2,3,4): body = struct.pack('>H',n)
    elif fc in (5,6):
        if len(values)!=1 or not 0<=values[0]<=65535: raise ValueError('需要一个 0..65535 值')
        if fc==5 and values[0] not in (0,1): raise ValueError('线圈值只能为 0/1')
        body=struct.pack('>H',0xFF00 if fc==5 and values[0] else values[0])
    elif fc==16:
        payload=b''.join(struct.pack('>H',v) for v in values)
        body=struct.pack('>HB',n,len(payload))+payload
    else:
        if any(v not in (0,1) for v in values): raise ValueError('线圈值只能为 0/1')
        payload=bytes(sum((values[i+j]<<j) for j in range(min(8,n-i))) for i in range(0,n,8))
        body=struct.pack('>HB',n,len(payload))+payload
    return seal(head+body)

def parse_response(frame, req):
    if not valid(frame): raise CRCError('CRC 校验失败')
    if frame[0]!=req[0]: raise ProtocolError('从机地址错误')
    fc=req[1]
    if frame[1]==fc|128:
        if len(frame)!=5: raise ProtocolError('异常帧长度错误')
        raise ExceptionResponse(EXCEPTIONS.get(frame[2],f'异常码 {frame[2]}'))
    if frame[1]!=fc: raise ProtocolError('功能码错误')
    n=int.from_bytes(req[4:6],'big')
    if fc in (1,2,3,4):
        size=(n+7)//8 if fc<3 else n*2
        if len(frame)!=size+5 or frame[2]!=size: raise ProtocolError('字节数量或帧长度错误')
        if fc<3: return [(frame[3+i//8]>>(i%8))&1 for i in range(n)]
        return list(struct.unpack('>'+'H'*n,frame[3:-2]))
    if len(frame)!=8 or frame[:6]!=req[:6]: raise ProtocolError('写响应回显错误')
    return []

class Framer:
    """滑窗恢复同步；支持半帧、前导噪声及多帧。"""
    def __init__(self, response=True): self.buffer=bytearray(); self.response=response; self.bad_crc=0
    def feed(self,data):
        self.buffer.extend(data); frames=[]
        while len(self.buffer)>=4:
            found=False
            for i in range(len(self.buffer)-3):
                b=self.buffer[i:]; fc=b[1]
                if fc&128 and self.response: n=5
                elif fc in (1,2,3,4): n=5+b[2] if self.response else 8
                elif fc in (5,6): n=8
                elif fc in (15,16): n=8 if self.response else (9+b[6] if len(b)>=7 else 999)
                else: continue
                if 4<=n<=256 and len(b)>=n:
                    candidate=bytes(b[:n])
                    if valid(candidate):
                        frames.append(candidate); del self.buffer[:i+n]; found=True; break
                    self.bad_crc+=1
            if not found: break
        if len(self.buffer)>512: del self.buffer[:-256]
        return frames

def decode(words, kind='UINT16', order='ABCD', scale=1):
    if kind=='HEX': return ' '.join(f'{v:04X}' for v in words)
    if kind=='二进制': return ' '.join(f'{v:016b}' for v in words)
    if kind in ('UINT16','INT16'):
        return [(v-65536 if kind=='INT16' and v>=32768 else v)*scale for v in words]
    out=[]
    for i in range(0,len(words)-1,2):
        raw=struct.pack('>HH',*words[i:i+2]); raw=bytes(raw['ABCD'.index(c)] for c in order)
        out.append(struct.unpack('>'+{'UINT32':'I','INT32':'i','FLOAT32':'f'}[kind],raw)[0]*scale)
    return out
