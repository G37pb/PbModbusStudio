import threading, random, struct
from dataclasses import dataclass, field
from .crc16 import seal, valid
from .address_space import SparseData, ADDRESS_COUNT

@dataclass
class Device:
    online: bool=True
    delay: float=0
    fault_enabled: bool=False
    fault: str='正常响应'
    drop: float=0.5
    exception: int=2
    coils: SparseData=field(default_factory=SparseData)
    discrete: SparseData=field(default_factory=SparseData)
    holding: SparseData=field(default_factory=lambda:SparseData([253,453]))
    inputs: SparseData=field(default_factory=lambda:SparseData([253,453]))

class SlaveBank:
    def __init__(self): self.devices={i:Device() for i in (1,2,3)}; self.lock=threading.RLock()
    def handle(self,req):
        with self.lock:
            if not valid(req) or len(req)<8: return None,0
            sid,fc=req[:2]; d=self.devices.get(sid)
            if not d or not d.online: return None,0
            fault=d.fault if d.fault_enabled else '正常响应'
            delay=d.delay if fault=='延迟响应' else 0
            if fault=='完全不响应' or (fault=='概率丢弃' and random.random()<d.drop): return None,delay
            a,n=struct.unpack('>HH',req[2:6]); code=0; body=b''
            table={1:d.coils,2:d.discrete,3:d.holding,4:d.inputs,5:d.coils,6:d.holding,15:d.coils,16:d.holding}.get(fc)
            count=1 if fc in (5,6) else n
            limit={1:2000,2:2000,3:125,4:125,5:1,6:1,15:1968,16:123}.get(fc,0)
            if table is None: code=1
            elif count<1 or count>limit: code=3
            elif a+count>ADDRESS_COUNT: code=2
            elif fc in (1,2,3,4,5,6) and len(req)!=8: code=3
            elif fc in (1,2):
                vals=table[a:a+n]; data=bytes(sum(vals[i+j]<<j for j in range(min(8,n-i))) for i in range(0,n,8)); body=bytes([len(data)])+data
            elif fc in (3,4): body=bytes([2*n])+struct.pack('>'+'H'*n,*table[a:a+n])
            elif fc in (5,6):
                if fc==5 and n not in (0,0xFF00): code=3
                else: table[a]=int(n==0xFF00) if fc==5 else n; body=req[2:6]
            else:
                size=(n+7)//8 if fc==15 else n*2
                if len(req)!=9+size or req[6]!=size: code=3
                else:
                    table[a:a+n]=[(req[7+i//8]>>(i%8))&1 for i in range(n)] if fc==15 else list(struct.unpack('>'+'H'*n,req[7:-2]))
                    body=req[2:6]
            if fault=='Modbus 异常响应': code=d.exception
            res=seal(bytes([sid,fc|128,code])) if code else seal(bytes([sid,fc])+body)
            if fault=='CRC 错误': res=res[:-1]+bytes([res[-1]^255])
            elif fault=='错误功能码': res=seal(res[:1]+bytes([fc^1])+res[2:-2])
            elif fault=='错误从机地址': res=seal(bytes([sid%247+1])+res[1:-2])
            elif fault=='截断响应帧': res=res[:-3]
            return res,delay
