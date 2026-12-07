import time,unittest,tkinter as tk
from types import SimpleNamespace
from ui.sakura import App

class ScrollResetTests(unittest.TestCase):
    def setUp(self):
        self.a=App()
        for sid in (1,2,3):self.a.add_virtual(sid)
        self.a.select_page(0);self.a.geometry('1200x850');self.a.update()
    def tearDown(self):
        self.a.close();end=time.monotonic()+.2
        while time.monotonic()<end:
            try:self.a.update()
            except tk.TclError:break
            time.sleep(.01)
    def wait(self,predicate,seconds=4):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.a.update()
            if predicate():return
            time.sleep(.005)
        self.fail('等待后台事件超时')
    def test_twenty_switches_wheel_and_table_boundary(self):
        a=self.a;labels=[]
        for page in a.pages:
            label=tk.Label(page.content,text='滚动验收');label.pack();tk.Frame(page.content,height=1800).pack();labels.append(label)
        for _ in range(20):
            for index in range(4):
                a.select_page(index);a.update();page=a.pages[index];page.canvas.yview_moveto(0)
                previous=[p.canvas.yview() for p in a.pages]
                a.wheel_router.attach(labels[index]);labels[index].event_generate('<MouseWheel>',delta=-120);a.update()
                self.assertGreater(page.canvas.yview()[0],0)
                for other in range(4):
                    if other!=index:self.assertEqual(a.pages[other].canvas.yview(),previous[other])
                self.assertEqual(labels[index].bindtags().count(a.wheel_router.tag),1)
        a.select_page(0);a.update();tree=a.polltree
        for i in range(20):tree.insert('','end',values=(i,))
        tree.configure(height=3);a.update();a.wheel_router.attach(tree);a.pages[0].canvas.yview_moveto(0)
        tree.event_generate('<MouseWheel>',delta=-120);a.update();self.assertGreater(tree.yview()[0],0);self.assertEqual(a.pages[0].canvas.yview()[0],0)
        tree.yview_moveto(1);tree.event_generate('<MouseWheel>',delta=-120);a.update();self.assertGreater(a.pages[0].canvas.yview()[0],0)
        for geometry in ('1120x780','1500x950','1200x850'):
            a.geometry(geometry);a.update();self.assertTrue(a.pages[0].canvas.cget('scrollregion'))
        a.pages[0].canvas.yview_moveto(.5);self.assertGreater(a.pages[0].canvas.yview()[0],0)
    def test_dynamic_height_scan_and_disconnect(self):
        a=self.a
        for count in (1,3,5,10):
            while len(a.task_model.tasks)<count:
                sid=len(a.task_model.tasks)+1;a.sid.set(str(sid));a.add_row()
            self.assertEqual(int(a.polltree['height']),min(5,count))
        a.connect();self.wait(lambda:a.transport is not None);a.timeout.set('20');a.start_poll();self.wait(lambda:len(a.latest.items)>=3)
        before=(len(a.latest.items),len(a.rows),len(a.records),a.transport);a.refresh()
        self.assertEqual((len(a.latest.items),len(a.rows),len(a.records),a.transport),before)
        a.connect();self.wait(lambda:a.transport is None and not a.pending and not a.closing_connection);self.assertFalse(a.poll)
        self.assertTrue(all(t.status=='已断开' for t in a.task_model.tasks.values()));self.assertTrue(a.history_keys)
        self.assertTrue(all(a.results.item(i,'values')[-1]=='历史数据' for i in a.results.get_children()))
        count=len(a.records);end=time.monotonic()+.2
        while time.monotonic()<end:a.update();time.sleep(.01)
        self.assertEqual(len(a.records),count)
    def test_reset_barrier_no_refill_and_preserve_tasks(self):
        a=self.a;a.timeout.set('300');a.period.set('100');a.add_row();a.connect();self.wait(lambda:a.transport is not None)
        a.start_poll();self.wait(lambda:bool(a.latest.items));transport=a.transport
        d=a.bank.devices[1];d.fault_enabled=True;d.fault='延迟响应';d.delay=.1
        sent=a.controller.stats['发送'];self.wait(lambda:a.controller.stats['发送']>sent)
        settings=(a.port.get(),a.baud.get(),a.sid.get(),a.scale.get(),a.decimals.get())
        a.begin_reset(dict(results=True,counts=True,timing=True,states=True,logs=True,tasks=False));self.wait(lambda:not a.resetting)
        self.assertIs(a.transport,transport);self.assertEqual(len(a.rows),1);self.assertFalse(a.latest.items);self.assertFalse(a.records);self.assertFalse(a.controller.times);self.assertFalse(a.controller.stats)
        self.assertEqual(a.task_model.tasks[1].status,'尚未通信');self.assertFalse(a.poll)
        self.assertEqual((a.port.get(),a.baud.get(),a.sid.get(),a.scale.get(),a.decimals.get()),settings)
        end=time.monotonic()+.2
        while time.monotonic()<end:a.update();time.sleep(.01)
        self.assertFalse(a.latest.items);self.assertFalse(a.records)
        a.begin_reset(dict(tasks=True));self.wait(lambda:not a.resetting);self.assertFalse(a.rows)
