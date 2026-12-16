import unittest
from tkinter import ttk
import test_bus_monitor as h

class MonitorToolbarTests(unittest.TestCase):
    def setUp(self):self.a=h.UITests().make()
    def tearDown(self):h.UITests().finish(self.a)
    def test_toolbar_between_filters_and_transactions_at_common_sizes(self):
        a=self.a;a.deiconify();a.maxsize(3200,2200);a.select_page(4)
        for width,height in ((1366,768),(1442,1014),(1920,1080)):
            with self.subTest(size=(width,height)):
                a.geometry(f'{width}x{height}+0+0');a.update()
                top=a.bus_log_toolbar.winfo_rooty();bottom=top+a.bus_log_toolbar.winfo_height()
                self.assertGreaterEqual(top,a.bus_filter_bar.winfo_rooty()+a.bus_filter_bar.winfo_height())
                self.assertLessEqual(bottom,a.bus_transaction_box.winfo_rooty())
                for button in a.bus_log_actions.winfo_children():
                    self.assertTrue(button.winfo_ismapped())
                    self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),a.winfo_rootx()+a.winfo_width())
                    self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),a.winfo_rooty()+a.winfo_height())
    def test_buttons_reuse_public_log_style_and_spacing(self):
        a=self.a;a.select_page(4);a.update()
        buttons=a.bus_log_actions.winfo_children();self.assertEqual(len(buttons),6)
        for button in buttons:
            self.assertIsInstance(button,ttk.Button)
            self.assertEqual(button.cget('style'),'')
            self.assertEqual(tuple(map(int,button.pack_info()['padx'])),(0,8))
        self.assertTrue(str(buttons[1].cget('text')).startswith('Ⅱ'))
        self.assertTrue(str(buttons[4].cget('text')).startswith('⇥'))
    def test_actions_stay_above_tables_on_expand_pause_and_page_switch(self):
        a=self.a;a.deiconify();a.geometry('1366x768');a.select_page(4);a.update()
        y=a.bus_log_actions.winfo_rooty()
        a.toggle_monitor_raw();a.pause_monitor();a.update()
        self.assertTrue(a.bus_raw_visible);self.assertEqual(a.bus_raw_body.winfo_manager(),'pack')
        self.assertEqual(a.bus_log_actions.winfo_rooty(),y)
        self.assertIn('恢复显示',a.bus_pause_button.cget('text'))
        a.select_page(0);a.update();a.select_page(4);a.update()
        self.assertTrue(a.bus_log_actions.winfo_ismapped());self.assertEqual(a.bus_log_actions.winfo_rooty(),y)
        a.toggle_monitor_raw();a.pause_monitor();a.update()
        self.assertEqual(a.bus_raw_body.winfo_manager(),'');self.assertIn('暂停显示',a.bus_pause_button.cget('text'))
        self.assertIsNone(a.transport);self.assertTrue(a.jobs.empty())
