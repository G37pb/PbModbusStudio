import unittest,time,queue
from unittest.mock import patch
from core.crc16 import seal
from core.modbus_rtu import request
from ui.frame_analysis import hex_bytes,analyze_frame
from ui.sakura import App

class FrameAnalysisTests(unittest.TestCase):
    def test_hex_input(self):
        for text in ('010400000002','01 04\n00 00 00 02','01\t04 00 00 00 02'):self.assertEqual(hex_bytes(text),bytes.fromhex('01 04 00 00 00 02'))
        for text in ('','0','GG','01,02'):
            with self.assertRaises(ValueError):hex_bytes(text)
    def test_requests_responses_exceptions(self):
        self.assertIn(('解析模式','请求帧'),analyze_frame(request(1,4,0,2)))
        self.assertIn(('解析模式','响应帧'),analyze_frame(seal(bytes.fromhex('01 04 04 00 FD 01 C5'))))
        rows=analyze_frame(seal(bytes.fromhex('01 84 02')));self.assertTrue(any('非法数据地址' in v for k,v in rows))
        bad=bytearray(request(1,3,0,2));bad[-1]^=1;self.assertIn(('CRC 校验','错误'),analyze_frame(bad))
        for fc,values in ((6,[2]),(5,[1])):
            frame=request(1,fc,0,values=values)
            with self.assertRaises(ValueError):analyze_frame(frame)
            self.assertIn(('CRC 校验','正确'),analyze_frame(frame,'请求帧'))
        frame=request(1,16,0,values=[1,2]);self.assertIn(('数据长度','4 字节'),analyze_frame(frame))
        with self.assertRaises(ValueError):analyze_frame(seal(bytes.fromhex('01 04 06 00 01')))

class ToolsUITests(unittest.TestCase):
    def test_devices_tools_log_role_and_slave_traffic(self):
        a=App();a.withdraw()
        def wait(fn):
            end=time.monotonic()+2
            while time.monotonic()<end:
                a.update()
                if fn():return
                time.sleep(.005)
            self.fail('等待从站工作线程事件超时')
        try:
            self.assertFalse(a.bank.devices);self.assertFalse(a.devtable.get_children());self.assertFalse(a.enabled.get());self.assertEqual(a.hexinput.get('1.0','end').strip(),'')
            for sid in (1,2):a.add_virtual(sid)
            with self.assertRaises(ValueError):a.add_virtual(1)
            for sid in (0,248):
                with self.assertRaises(ValueError):a.add_virtual(sid)
            a.devtable.selection_set('1');a.select_device();a.table.set('保持寄存器');a.da.set('10');a.dv.set('-1');a.enabled.set(True);a.fault.set('CRC 错误');a.edit_device()
            self.assertEqual(a.bank.devices[1].holding[10],65535);self.assertEqual(a.bank.devices[2].holding[10],0);self.assertFalse(a.bank.devices[2].fault_enabled)
            for name in ('线圈','离散输入','输入寄存器'):
                a.table.set(name);a.dv.set('1');a.edit_device()
            self.assertEqual(a.bank.devices[1].coils[10],1);self.assertEqual(a.bank.devices[1].discrete[10],1);self.assertEqual(a.bank.devices[1].inputs[10],1)
            a.fill_crc('01 04 00 00 00 02');self.assertEqual(a.crc_value,'71 CB');a.analyze(True);self.assertEqual(len(a.crc_history),1)
            frame=request(1,4,0,2);item=a.monitor.insert('','end',values=('','TX',frame.hex(' '),8,'正确',0,''));a.monitor.selection_set(item)
            a.log_to_crc();self.assertEqual(hex_bytes(a.hexinput.get('1.0','end')),frame[:-2]);a.log_to_analysis();self.assertEqual(hex_bytes(a.raw.get('1.0','end')),frame);self.assertIn('正确',a.raw_result.get())
            a.select_page(1)
            with patch('ui.sakura.messagebox.askyesno',return_value=False):a.connect()
            self.assertIsNone(a.transport)
            class Endpoint:
                class Serial:port='测试端口（无硬件）'
                serial=Serial()
                def __init__(self):self.rx=queue.Queue();self.sent=[]
                def read(self):
                    try:return self.rx.get(timeout=.01)
                    except queue.Empty:return b''
                def write(self,b):self.sent.append(b)
                def close(self):pass
            endpoint=Endpoint();a.transport=endpoint;a.mode=1;a.connection_display(('ignored',1))
            for index in (0,2,3,1)*5:a.select_page(index);self.assertEqual(a.mode,1)
            a.bank.devices[1].fault_enabled=False;endpoint.rx.put(frame);wait(lambda:a.slave_metrics[1][1]==1)
            self.assertEqual(a.slave_metrics[1][:3],[1,1,0]);self.assertTrue(endpoint.sent)
            endpoint.rx.put(seal(bytes.fromhex('01 04 FF FF 00 02')));wait(lambda:a.slave_metrics[1][2]==1)
            a.devtable.selection_set('2');a.delete_devices();self.assertNotIn(2,a.bank.devices)
            with patch('ui.tools_pages.messagebox.askyesno',return_value=True):a.clear_devices()
            self.assertFalse(a.bank.devices)
        finally:
            a.close();end=time.monotonic()+.2
            while time.monotonic()<end:
                try:a.update()
                except Exception:break
                time.sleep(.01)
