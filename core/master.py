import time
from collections import Counter
from .crc16 import valid
from .modbus_rtu import parse_response, ProtocolError, ExceptionResponse

class CommunicationFailure(TimeoutError):
    def __init__(self,result,detail=''):
        self.result=result;super().__init__(result+('：'+detail if detail else ''))

class Master:
    def __init__(self,transport,log=lambda *a:None,diagnostic=lambda *a:None,progress=lambda *a:None,cancelled=lambda:False):
        self.cancelled=cancelled;self.transport=transport;self.log=log;self.diagnostic=diagnostic;self.progress=progress
        self.stats=Counter();self.times=[];self.quarantine=False
    def note(self,result,frame=b'',detail='',ms=0):self.diagnostic(result,frame,detail,ms)
    def transact(self,req,timeout=1,retries=0):
        self.stats['事务']+=1
        n=int.from_bytes(req[4:6],'big');expected=5+((n+7)//8 if req[1]<3 else 2*n) if req[1] in (1,2,3,4) else 8
        last='响应超时'
        try:
            for attempt in range(retries+1):
                if self.cancelled():raise ValueError("Role changed: transaction cancelled")
                self.stats['尝试']+=1
                if attempt:self.progress('正在重试',req[0],attempt);self.note('重试',detail=f'从机 {req[0]}，重试 {attempt}/{retries}')
                # 保留原帧间隔，以及超时后一个超时窗口的迟到帧隔离。
                self.transport.drain(timeout if self.quarantine else self.transport.gap);self.quarantine=False
                if self.cancelled():raise ValueError('Role changed: transaction cancelled')
                self.progress('正在发送',req[0],attempt);start=time.monotonic()
                self.transport.write(req);self.stats['发送']+=1;self.log('TX',req,0)
                self.progress('等待响应',req[0],attempt);buffer=bytearray();received_at=start;last='响应超时';exception=False;saved_exception=None
                def plausible(raw):
                    if len(raw)<4:return False
                    if len(raw)==expected:return True
                    if raw[1]&128:return len(raw)==5
                    if raw[1] in (1,2,3,4):return len(raw)==5+raw[2]
                    return raw[1] in (5,6,15,16) and len(raw)==8
                def inspect(frame,complete=True):
                    nonlocal last,exception,saved_exception
                    ms=(time.monotonic()-start)*1000;self.log('RX',frame,ms)
                    if not complete:last='帧格式错误'
                    elif not valid(frame):last='CRC错误';self.stats['CRC错误']+=1
                    elif frame[0]!=req[0]:last='地址不匹配'
                    elif frame[1] not in (req[1],req[1]|128):last='功能码错误'
                    else:
                        try:values=parse_response(frame,req)
                        except ExceptionResponse as e:
                            last='Modbus异常响应';exception=True;saved_exception=e;e.result=last;self.stats['异常']+=1;self.note(last,frame,f'异常码 0x{frame[2]:02X}：{e}',ms);return None
                        except ProtocolError:last='帧格式错误'
                        else:return values
                    self.note(last,frame,'记录实际接收字节，继续等待合法响应',ms);return None
                def success(values):
                    elapsed=(time.monotonic()-start)*1000;self.stats['成功']+=1;self.times.append(elapsed);self.times=self.times[-10000:]
                    if buffer:self.log('RX',bytes(buffer),elapsed);self.note('帧格式错误',bytes(buffer),'合法响应后的多余字节',elapsed);buffer.clear()
                    self.stats['耗时样本']+=1;self.stats['耗时合计']+=elapsed
                    self.stats['最小耗时']=min(self.stats.get('最小耗时',elapsed),elapsed);self.stats['最大耗时']=max(self.stats.get('最大耗时',elapsed),elapsed)
                    self.note('执行成功',detail=f'从机 {req[0]}，事务成功',ms=elapsed);return values
                while time.monotonic()-start<timeout:
                    if self.cancelled():raise ValueError("Role changed: transaction cancelled")
                    chunk=self.transport.read()
                    if chunk:buffer.extend(chunk);received_at=time.monotonic()
                    while len(buffer)>=4:
                        found=None
                        for offset in range(len(buffer)-3):
                            b=buffer[offset:];fc=b[1];lengths={expected}
                            if fc&128:lengths.add(5)
                            elif fc in (1,2,3,4):lengths.add(5+b[2])
                            elif fc in (5,6,15,16):lengths.add(8)
                            for length in sorted(lengths):
                                if 4<=length<=256 and len(b)>=length and valid(b[:length]):found=(offset,length);break
                            if found:break
                        if not found:break
                        offset,length=found
                        if offset:inspect(bytes(buffer[:offset]),plausible(buffer[:offset]))
                        frame=bytes(buffer[offset:offset+length]);del buffer[:offset+length]
                        values=inspect(frame)
                        if values is not None:return success(values)
                        if exception:break
                    if exception:break
                    quiet=time.monotonic()-received_at>=max(self.transport.gap,.02)
                    if buffer and ((quiet and len(buffer)>=expected) or len(buffer)>=512):
                        raw=bytes(buffer);buffer.clear()
                        complete=plausible(raw)
                        values=inspect(raw,complete or valid(raw))
                        if values is not None:return success(values)
                        if exception:break
                if buffer:
                    raw=bytes(buffer);values=inspect(raw,plausible(raw) or valid(raw))
                    if values is not None:return success(values)
                if not exception:
                    self.stats['超时']+=1;self.note('响应超时',detail=f'等待合法响应达到 {timeout*1000:g} ms；本次请求结果：{last}')
                self.quarantine=True
            self.stats['失败']+=1;self.note('事务结束',detail=f'最终事务结果：{last}')
            if saved_exception is not None:raise saved_exception
            raise CommunicationFailure(last)
        except OSError as e:
            if isinstance(e,CommunicationFailure):raise
            self.stats['失败']+=1;self.note('串口错误',detail=str(e));raise
