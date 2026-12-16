import time, threading
import serial
from serial.tools import list_ports
from .modbus_rtu import Framer

def ports():
    return [(p.device,f'{p.device} | {p.description} | VID/PID {p.vid:04X}:{p.pid:04X}' if p.vid is not None and p.pid is not None else f'{p.device} | {p.description} | {p.hwid}') for p in list_ports.comports()]

class SerialTransport:
    def __init__(self,port,baudrate=9600,bytesize=8,parity='N',stopbits=1):
        self.serial=serial.Serial(port,baudrate,bytesize,parity,stopbits,timeout=0.01,write_timeout=0.5)
        self.gap=max(0.004,3.5*(1+bytesize+(parity!='N')+stopbits)/baudrate)
    def read(self): return self.serial.read(max(1,min(self.serial.in_waiting,256)))
    def write(self,data): self.serial.write(data); self.serial.flush()
    def drain(self,duration):
        end=time.monotonic()+duration
        while time.monotonic()<end and not getattr(self,'cancelled',lambda:False)(): self.read()
        self.serial.reset_input_buffer()
    def close(self): self.serial.close()

class MemoryTransport:
    def __init__(self,bank): self.bank=bank; self.pending=b''; self.ready=0; self.gap=.004; self.closed=False
    def write(self,data):
        if self.closed: raise OSError('传输已关闭')
        res,delay=self.bank.handle(data); self.pending=res or b''; self.ready=time.monotonic()+delay
    def read(self):
        if self.closed: raise OSError('传输已关闭')
        time.sleep(.001)
        if time.monotonic()<self.ready: return b''
        data=self.pending[:2]; self.pending=self.pending[2:]; return data
    def drain(self,duration): self.pending=b''
    def close(self): self.closed=True
