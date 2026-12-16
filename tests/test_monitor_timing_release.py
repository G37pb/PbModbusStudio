import unittest
from unittest.mock import patch
import test_bus_monitor as h
from core.bus_monitor import MonitorEngine
from core.modbus_rtu import request
from core.crc16 import seal
from ui.monitor_text import latency_text,export_chinese

class MonitorTimingReleaseTests(unittest.TestCase):
    def pair(self):return h.EngineTests().pair()
    def test_same_usb_batch_is_not_a_zero_duration(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req+res,1)
        tx=m.transactions[0];self.assertEqual(tx.status,'observed');self.assertIsNone(tx.latency_ms)
        self.assertEqual(m.duration_count,0);self.assertIsNone(m.snapshot()[4]['average'])
        self.assertEqual(m.stats['unmeasurable_timing'],1);self.assertIn('USB buffering',tx.note)
    def test_separate_batches_have_host_observation_duration(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.feed(res,1.025)
        self.assertAlmostEqual(m.transactions[0].latency_ms,25);self.assertAlmostEqual(m.snapshot()[4]['average'],25)
    def test_response_prefix_shared_with_request_is_unmeasurable(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req+res[:4],1);m.feed(res[4:],1.02)
        self.assertIsNone(m.transactions[0].latency_ms);self.assertEqual(m.transactions[0].response.start,1)
    def test_fragmented_response_uses_first_received_byte_batch(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.feed(res[:4],1.01);m.feed(res[4:],1.03)
        self.assertAlmostEqual(m.transactions[0].latency_ms,10)
    def test_fragmented_request_uses_last_received_byte_batch(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req[:3],1);m.feed(req[3:],1.01);m.feed(res,1.03)
        self.assertAlmostEqual(m.transactions[0].latency_ms,20)
    def test_unmeasurable_samples_do_not_lower_average_or_minimum(self):
        req,res=self.pair();m=MonitorEngine();m.feed(req,1);m.feed(res,1.02)
        req2=request(8,3,128,1);res2=seal(bytes([8,3,2,0,42]));m.feed(req2+res2,1.05)
        self.assertEqual(m.duration_count,1);self.assertAlmostEqual(m.snapshot()[4]['average'],20)
        self.assertAlmostEqual(m.duration_min,20);self.assertIsNone(m.duration_last)
    def test_internal_256_byte_chunks_do_not_invent_receipt_times(self):
        req,res=self.pair();m=MonitorEngine();m.feed(b'\xff'*250+req+res,1)
        self.assertIsNone(m.transactions[0].latency_ms);self.assertEqual(m.received_at,[])
    def test_timestamp_metadata_is_bounded_and_cleared(self):
        m=MonitorEngine(buffer_limit=256)
        for n in range(20):
            m.feed(b'\xff'*255,1+n*.001);self.assertEqual(len(m.received_at),len(m.buffer));self.assertLess(len(m.received_at),256)
        m.clear();self.assertEqual(m.received_at,[]);m.feed(b'\xff',2);m.finish(now=3);self.assertEqual(m.received_at,[])
    def test_default_60ms_and_custom_20ms_fragment_tolerance(self):
        req,_=self.pair();m=MonitorEngine();self.assertAlmostEqual(m.gap,.06)
        m.feed(req[:3],1);m.feed(req[3:],1.04);self.assertEqual(m.transactions[0].request.raw,req)
        custom=MonitorEngine(usb_tolerance=.02);custom.feed(req[:3],1);custom.tick(1.03)
        self.assertEqual(len(custom.frames),1);self.assertAlmostEqual(custom.gap,.02)
    def test_sub_display_resolution_is_never_formatted_as_zero(self):
        self.assertEqual(latency_text(.001),'<0.01');self.assertEqual(latency_text(None,True),'无法准确测量')
        self.assertEqual(latency_text(None),'—')

class MonitorTimingUITests(unittest.TestCase):
    def test_unmeasurable_timing_ui_and_export(self):
        a=h.UITests().make()
        try:
            req,res=h.EngineTests().pair();a.bus_engine=MonitorEngine();a.bus_engine.feed(req+res,1);a.refresh_monitor()
            self.assertIn('无法准确测量',a.bus_transactions.item('1','values'))
            self.assertEqual(a.bus_cardvars['average'].get(),'无法测量')
            raw,tx=a.filtered_monitor();text=export_chinese(raw,tx)
            self.assertIn('无法准确测量响应耗时',text);self.assertNotIn('0.00',text)
        finally:h.UITests().finish(a)
    def test_ui_default_60ms_and_custom_setting_reaches_worker(self):
        with patch('core.passive_serial.serial.Serial',h.SpySerial):
            a=h.UITests().make()
            try:
                self.assertEqual(a.bus_usb.get(),'60');self.assertIn('60ms',a.bus_usb_tooltip.text)
                a.select_page(4);a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.bus_usb.set('75');a.start_monitor()
                h.UITests().wait(a,lambda:a.transport is not None and not a.pending)
                self.assertAlmostEqual(a.bus_engine.gap,.075)
                self.assertEqual(h.SpySerial.instances[-1].calls.count('WRITE'),0)
            finally:h.UITests().finish(a)

    def test_unmeasurable_card_fits_small_high_dpi_window(self):
        import subprocess,sys
        child=r"""
import tkinter as tk,serial,time
serial.Serial=lambda *a,**k: (_ for _ in ()).throw(AssertionError('No physical serial'))
original=tk.Tk.__init__
def init(self,*a,**k):original(self,*a,**k);self.tk.call('tk','scaling',2)
tk.Tk.__init__=init
from ui.sakura import App
from core.bus_monitor import MonitorEngine
from core.modbus_rtu import request
from core.crc16 import seal
import ui.main_window
ui.main_window.ports=lambda:[]
a=App()
try:
 a.geometry('1366x768');a.select_page(4);a.bus_engine=MonitorEngine();a.bus_engine.feed(request(7,3,128,1)+seal(bytes([7,3,2,0,42])),1);a.refresh_monitor()
 for _ in range(5):a.update();time.sleep(.02)
 label=a.bus_number_labels[4];assert label.winfo_width()>=label.winfo_reqwidth(),(label.winfo_width(),label.winfo_reqwidth())
finally:
 a.close()
 for _ in range(20):
  try:a.update();time.sleep(.01)
  except tk.TclError:break
"""
        result=subprocess.run([sys.executable,'-B','-c',child],capture_output=True,text=True,timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
