import time,unittest
from core.crc16 import seal
from core.master import Master,CommunicationFailure
from core.modbus_rtu import request,ExceptionResponse

class ScriptedTransport:
    gap=.001
    def __init__(self,packets):self.packets=list(packets);self.pending=b'';self.sent=[];self.drains=[]
    def drain(self,duration):self.drains.append(duration)
    def write(self,b):self.sent.append(b);self.pending=self.packets.pop(0) if self.packets else b''
    def read(self):time.sleep(.001);b=self.pending;self.pending=b'';return b

class CommunicationResultsTests(unittest.TestCase):
    good=bytes.fromhex('01 04 04 00 FD 01 C5  AB B7')
    def run_case(self,frames):
        t=ScriptedTransport(frames);logs=[];notes=[];progress=[]
        m=Master(t,lambda *a:logs.append(a),lambda *a:notes.append(a),lambda *a:progress.append(a));return t,m,logs,notes,progress
    def test_actual_failure_reasons_and_hex(self):
        wrong_crc=self.good[:-1]+bytes([self.good[-1]^1])
        exception_crc=bytearray(seal(bytes.fromhex('01 84 02')));exception_crc[-1]^=1
        cases=[('CRC错误',wrong_crc),('CRC错误',bytes(exception_crc)),('地址不匹配',seal(b'\x02'+self.good[1:-2])),('功能码错误',seal(b'\x01\x05'+self.good[2:-2])),('帧格式错误',seal(bytes.fromhex('01 04 02 00 01'))),('帧格式错误',b'\x01\x04\x04\x00')]
        for reason,frame in cases:
            with self.subTest(reason=reason):
                t,m,logs,notes,p=self.run_case([frame])
                with self.assertRaises(CommunicationFailure) as e:m.transact(request(1,4,0,2),.03)
                self.assertEqual(e.exception.result,reason);self.assertEqual(len(t.sent),1);self.assertEqual(m.stats['失败'],1)
                self.assertTrue(any(row[0]=='RX' and row[1]==frame for row in logs));self.assertTrue(any(row[0]==reason for row in notes))
    def test_no_data_no_fake_rx_and_retry_counts(self):
        t,m,logs,notes,p=self.run_case([b'',b'',b''])
        with self.assertRaises(CommunicationFailure):m.transact(request(1,4,0,2),.01,2)
        self.assertEqual(len(t.sent),3);self.assertEqual(m.stats['事务'],1);self.assertEqual(m.stats['失败'],1);self.assertEqual(m.stats['超时'],3)
        self.assertFalse(any(row[0]=='RX' for row in logs));self.assertEqual(sum(row[0]=='重试' for row in notes),2)
        self.assertEqual(t.drains[1:],[.01,.01])
    def test_error_then_legal_response_is_final_success(self):
        bad=self.good[:-1]+bytes([self.good[-1]^1]);t,m,logs,notes,p=self.run_case([bad+self.good])
        self.assertEqual(m.transact(request(1,4,0,2),.05),[253,453]);self.assertEqual(m.stats['成功'],1);self.assertEqual(m.stats['失败'],0)
        self.assertTrue(any(row[0]=='CRC错误' and row[1]==bad for row in notes));self.assertEqual(notes[-1][0],'执行成功');self.assertEqual(len(t.sent),1)
    def test_exception_and_serial_error(self):
        t,m,logs,notes,p=self.run_case([seal(bytes.fromhex('01 84 02'))])
        with self.assertRaises(ExceptionResponse):m.transact(request(1,4,0,2),.03)
        self.assertEqual(m.stats['异常'],1);self.assertEqual(m.stats['失败'],1);self.assertIn('0x02',next(row[2] for row in notes if row[0]=='Modbus异常响应'))
        t,m,logs,notes,p=self.run_case([])
        def broken(b):raise OSError('设备拔出')
        t.write=broken
        with self.assertRaises(OSError):m.transact(request(1,4,0,2),.03)
        self.assertEqual(m.stats['失败'],1);self.assertTrue(any(row[0]=='串口错误' for row in notes))
    def test_success_timing_samples(self):
        t,m,logs,notes,p=self.run_case([self.good,self.good])
        for _ in range(2):m.transact(request(1,4,0,2),.03)
        self.assertEqual(m.stats['发送'],2);self.assertEqual(m.stats['耗时样本'],2);self.assertGreaterEqual(m.stats['最大耗时'],m.stats['最小耗时'])
    def test_ui_last_result_not_overwritten_and_history(self):
        from ui.sakura import App
        a=App();a.withdraw();a.add_virtual(1);a.select_page(0);a.timeout.set('40')
        def wait(fn):
            end=time.monotonic()+2
            while time.monotonic()<end:
                a.update()
                if fn():return
                time.sleep(.005)
            self.fail('等待事务结果超时')
        try:
            self.assertEqual(a.retry.get(),'0');a.connect();wait(lambda:a.transport is not None)
            a.execute();wait(lambda:a.cardvars[-1].get()=='执行成功')
            a.operation_display((request(1,4,0,2),0,None));a.progress_display(('等待响应',1,0))
            self.assertEqual(a.cardvars[-1].get(),'执行成功')
            a.bank.devices[1].fault_enabled=True;a.bank.devices[1].fault='CRC 错误'
            for count in (1,2):
                a.execute();wait(lambda:a.controller.stats['失败']==count and a.cardvars[-1].get()=='CRC错误')
            self.assertEqual(a.controller.stats['发送'],3);self.assertEqual(a.controller.stats['事务'],3)
            self.assertTrue(all(a.results.item(i,'values')[-1]=='历史数据' for i in a.results.get_children()))
            self.assertTrue(any(row[1]=='CRC错误' and row[3]>0 for row in a.records))
            id=a.task_model.add((1,4,0,2,1000));other=a.task_model.add((2,4,0,2,1000))
            a.task_model.tasks[id].status='串口错误'
            a.transport.close();a.transport=None;a.connection_display('● 串口断开 / 设备拔出')
            self.assertEqual(a.task_model.tasks[id].status,'串口错误');self.assertEqual(a.task_model.tasks[other].status,'已断开')
        finally:
            a.close();end=time.monotonic()+.2
            while time.monotonic()<end:
                try:a.update()
                except Exception:break
                time.sleep(.01)
