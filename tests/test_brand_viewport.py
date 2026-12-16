import json,subprocess,sys,time,unittest
import test_bus_monitor as h

class BrandViewportTests(unittest.TestCase):
    def test_brand_is_complete_and_constant_on_all_pages(self):
        a=h.UITests().make()
        try:
            a.deiconify();a.geometry('1442x1014');a.update();heights=[]
            for page in range(5):
                a.select_page(page);a.update();c=a.brand_canvas;heights.append(c.winfo_height())
                for tag in ('brand_logo','brand_title','brand_subtitle'):
                    b=c.bbox(tag);self.assertIsNotNone(b);self.assertGreaterEqual(b[1],0);self.assertLessEqual(b[3],c.winfo_height())
                self.assertFalse(a.brand_frame.pack_propagate())
            self.assertEqual(len(set(heights)),1)
        finally:h.UITests().finish(a)
    def test_detail_scrollbar_has_reserved_space(self):
        a=h.UITests().make()
        try:
            a.deiconify();a.geometry('1366x768');a.select_page(4);a.update()
            bar=a.bus_detail_scrollbar;text=a.bus_detail
            self.assertTrue(bar.winfo_ismapped());self.assertGreater(bar.winfo_width(),5)
            self.assertLessEqual(text.winfo_rootx()+text.winfo_width(),bar.winfo_rootx())
        finally:h.UITests().finish(a)
    def test_footer_remains_visible_when_raw_expanded(self):
        a=h.UITests().make()
        try:
            a.deiconify();a.maxsize(3200,2200);a.geometry('1920x1080');a.select_page(4);a.toggle_monitor_raw();a.update()
            bottom=a.bus_log_actions.winfo_rooty()-a.winfo_rooty()+a.bus_log_actions.winfo_height()
            self.assertLessEqual(bottom,a.winfo_height());self.assertEqual(a.pages[4].canvas.yview(),(0.,1.))
        finally:h.UITests().finish(a)
    def test_nine_size_dpi_combinations_in_isolated_processes(self):
        child=r"""
import sys,time,json,tkinter as tk,serial
serial.Serial=lambda *a,**k: (_ for _ in ()).throw(AssertionError('Physical serial forbidden'))
w,h,dpi=map(int,sys.argv[1:]);original=tk.Tk.__init__
def init(self,*args,**kw):
 original(self,*args,**kw);self.tk.call('tk','scaling',(dpi/100)*(96/72))
tk.Tk.__init__=init
from ui.sakura import App
import ui.main_window
ui.main_window.ports=lambda:[]
a=App();a.maxsize(3200,2200);a.geometry(f'{w}x{h}+0+0');a.select_page(4)
for _ in range(8):a.update();time.sleep(.02)
c=a.brand_canvas
for tag in ('brand_logo','brand_title','brand_subtitle'):
 b=c.bbox(tag);assert b and b[1]>=0 and b[3]<=c.winfo_height(),(tag,b,c.winfo_height())
for widget in (a.bus_start_button,a.bus_transactions,a.bus_log_actions):
 y=widget.winfo_rooty()-a.winfo_rooty();assert widget.winfo_ismapped() and y>=0 and y+widget.winfo_height()<=a.winfo_height(),(str(widget),y,widget.winfo_height(),h)
assert a.bus_transactions.winfo_height()>40
assert a.bus_detail_scrollbar.winfo_ismapped()
assert a.pages[4].canvas.yview()==(0.,1.)
a.close()
for _ in range(20):
 try:a.update();time.sleep(.01)
 except tk.TclError:break
print('layout verified')
"""
        for w,height in ((1366,768),(1442,1014),(1920,1080)):
            for dpi in (100,125,150):
                with self.subTest(size=(w,height),dpi=dpi):
                    r=subprocess.run([sys.executable,'-B','-c',child,str(w),str(height),str(dpi)],capture_output=True,text=True,timeout=25)
                    self.assertEqual(r.returncode,0,r.stdout+r.stderr)
