import copy
import csv
import io
import unittest
from unittest.mock import patch
import test_bus_monitor as h
from core.bus_monitor import MonitorEngine
from ui.monitor_text import DIRECTIONS,STATUSES,CRC_STATES,REASONS,enum_value,enum_label,reason_text,export_chinese

class MonitorChineseTests(unittest.TestCase):
    def test_enum_roundtrip(self):
        for mapping in (DIRECTIONS,STATUSES,CRC_STATES):
            for key,label in mapping.items():
                self.assertEqual(enum_label(mapping,key),label);self.assertEqual(enum_value(mapping,label),key)
        self.assertEqual(DIRECTIONS[''],'全部方向');self.assertEqual(STATUSES[''],'全部状态')
    def test_reason_mapping_and_technical_meaning(self):
        for source,target in REASONS.items():self.assertEqual(reason_text(source),target)
        self.assertIn('不代表',reason_text('no response captured within observation window (not proof of master timeout)'))
        self.assertIn('无法确定寄存器地址',reason_text('No unique observed request; register address unknown'))
        self.assertIn('回波',reason_text('Context suggests response; echo/repeated request cannot be excluded'))
    def test_composed_reason_and_exception(self):
        note='Tentative request; request and response are structurally identical/ambiguous; no response captured within observation window (not proof of master timeout)'
        self.assertNotIn('request',reason_text(note));self.assertIn('主站',reason_text(note))
        self.assertIn('非法数据地址',reason_text('Exception code 2'))
    def test_chinese_export_does_not_mutate_model(self):
        m=MonitorEngine();req,res=h.EngineTests().pair();m.feed(req,1);m.feed(res,1.01)
        _,frames,tx,_,_=m.snapshot();before=copy.deepcopy((frames,tx))
        text=export_chinese(frames,tx);rows=list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0][0],'记录类型');self.assertEqual(rows[-1][0],'事务');self.assertIn('已观测到应答',text)
        self.assertNotIn('observed',text);self.assertEqual((frames,tx),before)
        self.assertIn('原始帧',export_chinese(frames,tx,False))

class MonitorLayoutTests(unittest.TestCase):
    def setUp(self):self.a=h.UITests().make()
    def tearDown(self):h.UITests().finish(self.a)
    def populate(self):
        req,res=h.EngineTests().pair();self.a.bus_engine=MonitorEngine();self.a.bus_engine.feed(req,1);self.a.bus_engine.feed(res,1.01);self.a.refresh_monitor();self.a.update()
    def test_chinese_dropdown_defaults(self):
        a=self.a
        self.assertEqual(a.bus_filters['direction'].get(),'全部方向');self.assertEqual(a.bus_filters['status'].get(),'全部状态')
        self.assertEqual(tuple(a.bus_filter_widgets['direction']['values']),tuple(DIRECTIONS.values()))
        self.assertEqual(tuple(a.bus_filter_widgets['status']['values']),tuple(STATUSES.values()))
    def test_chinese_filter_preserves_enums(self):
        self.populate();a=self.a;a.bus_filters['direction'].set('应答帧');a.bus_filters['status'].set('已观测到应答')
        raw,tx=a.filtered_monitor();self.assertEqual(len(raw),1);self.assertEqual(len(tx),1)
        self.assertEqual(raw[0]['kind'],'response');self.assertEqual(tx[0]['status'],'observed')
        a.reset_monitor_filters();self.assertEqual(a.bus_filters['status'].get(),'全部状态')
    def test_chinese_rows_details_and_cards(self):
        self.populate();a=self.a
        self.assertIn('已观测到应答',a.bus_transactions.item('1','values'))
        a.bus_transactions.selection_set('1');a.monitor_detail()
        self.assertIn('事务状态：已观测到应答',a.bus_detail.get('1.0','end'))
        self.assertEqual(len(a.bus_values.get_children()),3);self.assertEqual(a.bus_cardvars['tx'].get(),'0 字节')
        self.assertIn('ms',a.bus_cardvars['average'].get())
    def test_common_log_visibility_and_no_role_side_effect(self):
        a=self.a;self.assertEqual(a.common_logs.winfo_manager(),'pack')
        a.select_page(4);a.update();self.assertEqual(a.common_logs.winfo_manager(),'')
        a.select_page(2);a.update();self.assertEqual(a.common_logs.winfo_manager(),'pack')
        self.assertIsNone(a.transport);self.assertTrue(a.jobs.empty())
    def test_raw_collapsible_and_scrollable(self):
        a=self.a;self.assertFalse(a.bus_raw_visible);self.assertEqual(a.bus_raw_body.winfo_manager(),'')
        a.toggle_monitor_raw();self.assertEqual(a.bus_raw_body.winfo_manager(),'pack')
        a.toggle_monitor_raw();self.assertEqual(a.bus_raw_body.winfo_manager(),'')
        self.assertTrue(a.bus_frames.cget('xscrollcommand'));self.assertTrue(a.bus_transactions.cget('yscrollcommand'))
    def test_usb_tooltip(self):
        self.assertIn('60ms',self.a.bus_usb_tooltip.text);self.assertIn('CRC',self.a.bus_usb_tooltip.text)
    def test_viewport_1366_and_1920(self):
        a=self.a;a.deiconify();a.maxsize(3000,2000);a.select_page(4)
        for width,height in ((1366,768),(1920,1080)):
            with self.subTest(size=(width,height)):
                a.geometry(f'{width}x{height}+0+0');a.update();a.monitor_resize();a.update()
                origin=a.winfo_rooty()
                for widget in (a.bus_start_button,a.bus_cards,a.bus_filter_bar,a.bus_transactions):
                    bottom=widget.winfo_rooty()-origin+widget.winfo_height()
                    self.assertLess(bottom,a.winfo_height(),(width,height,widget,bottom,a.winfo_height()))
                self.assertLess(a.bus_values.winfo_rootx(),a.bus_detail.winfo_rootx())
                self.assertEqual(a.common_logs.winfo_manager(),'')
