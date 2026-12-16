import unittest
from core.crc16 import crc16,valid,seal
from core.modbus_rtu import *
from core.slave import SlaveBank
from core.serial_transport import MemoryTransport
from core.master import Master

class Tests(unittest.TestCase):
    def setUp(self): self.bank=SlaveBank(); self.t=MemoryTransport(self.bank); self.m=Master(self.t)
    def test_crc_vectors(self):
        self.assertEqual(crc16(b'123456789'),0x4B37)
        self.assertEqual(seal(bytes.fromhex('01 04 00 00 00 02')),bytes.fromhex('01 04 00 00 00 02 71 CB'))
        self.assertTrue(valid(bytes.fromhex('01 03 00 00 00 0A C5 CD')))
    def test_read_write(self):
        for fc in (3,4): self.assertEqual(self.m.transact(request(1,fc,0,2),.05),[253,453])
        for fc,vs in ((6,[123]),(16,[123,456])):
            self.m.transact(request(1,fc,0,values=vs),.05)
            self.assertEqual(self.m.transact(request(1,3,0,len(vs)),.05),vs)
    def test_bits(self):
        for fc,vs in ((5,[1]),(15,[1,0,1,1,0,1,0,1,1])):
            self.m.transact(request(1,fc,0,values=vs),.05)
            self.assertEqual(self.m.transact(request(1,1,0,len(vs)),.05),vs)
        self.assertEqual(self.m.transact(request(1,2,0,2),.05),[0,0])
    def test_signed(self): self.assertEqual(decode([65535,32768],'INT16'),[-1,-32768])
    def test_half_noise(self):
        f=Framer(); b=bytes.fromhex('01 04 04 00 FD 01 C5'); b=seal(b)
        self.assertEqual(f.feed(b'\x99\x88'+b[:4]),[]); self.assertEqual(f.feed(b[4:]),[b])
    def test_errors(self):
        req=request(1,4,0,2); res,_=self.bank.handle(req)
        with self.assertRaises(CRCError): parse_response(res[:-1]+bytes([res[-1]^1]),req)
        for b in (seal(bytes([2])+res[1:-2]),seal(res[:1]+b'\x03'+res[2:-2])):
            with self.assertRaises(ProtocolError): parse_response(b,req)
    def test_exception(self):
        with self.assertRaises(ExceptionResponse): self.m.transact(seal(bytes.fromhex('01 04 FF FF 00 02')),.05)
    def test_multi_offline_recovery(self):
        for sid in (1,2,3): self.assertEqual(self.m.transact(request(sid,4,0,2),.05),[253,453])
        self.bank.devices[2].online=False
        with self.assertRaises(TimeoutError): self.m.transact(request(2,4,0,2),.02)
        self.bank.devices[2].online=True
        self.assertEqual(self.m.transact(request(2,4,0,2),.05),[253,453])
    def test_faults(self):
        d=self.bank.devices[1]; d.fault_enabled=True
        for mode in ('CRC 错误','错误功能码','错误从机地址','截断响应帧','完全不响应'):
            d.fault=mode
            with self.assertRaises(TimeoutError): self.m.transact(request(1,4,0,2),.02)
    def test_limits(self):
        for args in ((1,3,0,126),(1,4,65535,2),(0,4,0,2)):
            with self.assertRaises(ValueError): request(*args)
    def test_release(self):
        self.t.close()
        with self.assertRaises(OSError): self.m.transact(request(1,4,0,2),.02)
    def test_orders(self): self.assertEqual(decode([0x3f80,0],'FLOAT32'),[1.0])

if __name__=='__main__': unittest.main()
