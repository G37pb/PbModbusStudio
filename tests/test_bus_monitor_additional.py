import unittest
from unittest.mock import patch
import test_bus_monitor as h
from core.bus_monitor import MonitorEngine
from core.master import Master
from core.modbus_rtu import request
from core.crc16 import seal

class AdditionalMonitorTests(unittest.TestCase):
    def test_write_transaction_retains_payload(self):
        req,res=h.EngineTests().pair(16);m=MonitorEngine();m.feed(req,1);m.feed(res,1.01)
        self.assertEqual(m.transactions[0].values,[123,456,789])
    def test_partial_crc_is_unverified(self):
        req,_=h.EngineTests().pair();m=MonitorEngine();m.feed(req[:5],1);m.tick(1.07)
        self.assertEqual(m.frames[-1].crc_state,'UNVERIFIED');self.assertEqual(m.stats['crc_errors'],0)
    def test_high_baud_gap_floor(self):
        self.assertAlmostEqual(MonitorEngine(baud=115200).rtu_gap,.00175)
    def test_cancel_after_drain_before_write(self):
        cancelled=[False]
        class T:
            gap=.01
            def drain(self,t):cancelled[0]=True
            def write(self,data):raise AssertionError('Cancelled write')
        with self.assertRaises(ValueError):Master(T(),cancelled=lambda:cancelled[0]).transact(request(7,3,0,1))
    def test_exports_do_not_touch_transport(self):
        import tempfile
        from pathlib import Path
        with patch('core.serial_transport.serial.Serial',side_effect=AssertionError('Real COM forbidden')):
            a=h.UITests().make()
            try:
                a.bus_engine=MonitorEngine();req,res=h.EngineTests().pair();a.bus_engine.feed(req+res,1)
                a.bus_filters['sid'].set('7');a.bus_filters['fc'].set('0x03');a.refresh_monitor()
                self.assertEqual(len(a.bus_transactions.get_children()),1)
                a.bus_frames.selection_set(str(a.bus_engine.frames[0].id));a.copy_monitor()
                self.assertEqual(a.clipboard_get(),req.hex(' ').upper())
                with tempfile.TemporaryDirectory() as tmp:
                    for mode in (True,False):
                        p=Path(tmp,'monitor.csv' if mode else 'monitor.txt')
                        with patch('ui.bus_monitor.filedialog.asksaveasfilename',return_value=str(p)):a.export_monitor(mode)
                        self.assertIn('事务',p.read_text(encoding='utf-8-sig'))
                self.assertIsNone(a.transport)
            finally:h.UITests().finish(a)
    def test_old_slave_delayed_response_cancelled(self):
        import time
        from ui.sakura import App
        req,res=h.EngineTests().pair()
        class OldEndpoint:
            def __init__(self):self.once=True;self.writes=[];self.closed=False
            def read(self):
                if self.once:self.once=False;return req
                time.sleep(.002);return b''
            def write(self,data):self.writes.append(data)
            def close(self):self.closed=True
        a=App();a.withdraw()
        try:
            a.add_virtual(7)
            old=OldEndpoint()
            with patch.object(a.bank,'handle',return_value=(res,.15)):
                a.transport=old;a.mode=1
                h.UITests().wait(a,lambda:a.slave_metrics[7][0]>=1)
                a.select_page(4);h.UITests().wait(a,lambda:a.transport is None and not a.pending)
            self.assertTrue(old.closed);self.assertEqual(old.writes,[])
        finally:h.UITests().finish(a)
    def test_exit_while_monitor_active_closes_endpoint(self):
        with patch('core.passive_serial.serial.Serial',h.SpySerial):
            a=h.UITests().make();a.select_page(4);a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.start_monitor()
            h.UITests().wait(a,lambda:a.transport is not None and not a.pending)
            spy=h.SpySerial.instances[-1];h.UITests().finish(a)
            self.assertTrue(spy.closed);self.assertNotIn('WRITE',spy.calls)
