import threading
import unittest
from unittest.mock import patch
import test_bus_monitor as h
from core.passive_serial import PassiveSerial

class PendingTransitionTests(unittest.TestCase):
    def exercise(self,switch):
        entered=threading.Event();release=threading.Event()
        class Slow(h.SpySerial):
            def open(self):
                entered.set();release.wait(1);super().open()
        with patch('core.passive_serial.serial.Serial',Slow):
            a=h.UITests().make()
            try:
                a.select_page(4);a.portmap['Synthetic']='FAKE';a.port.set('Synthetic');a.start_monitor()
                h.UITests().wait(a,entered.is_set)
                spy=Slow.instances[-1]
                if switch:a.select_page(0)
                else:a.stop_monitor()
                release.set()
                h.UITests().wait(a,lambda:a.transport is None and not a.pending)
                self.assertTrue(spy.closed);self.assertNotIn('WRITE',spy.calls)
                self.assertFalse(a.poll);self.assertIsNone(a.controller)
            finally:release.set();h.UITests().finish(a)
    def test_stop_during_open(self):self.exercise(False)
    def test_switch_page_during_open(self):self.exercise(True)
