import time,unittest
from ui.sakura import App

class UIPollingTests(unittest.TestCase):
    def test_queue_scheduler_tables_and_controls(self):
        a=App();a.withdraw()
        for sid in (1,2,3):a.add_virtual(sid)
        a.select_page(0)
        def wait(predicate,seconds=3):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                a.update()
                if predicate():return
                time.sleep(.01)
            self.fail('界面后台状态未在期限内完成')
        try:
            self.assertEqual(a.title(),'PbModbus Studio - 工业通信调试')
            self.assertTrue(a.online.get());self.assertFalse(a.enabled.get())
            self.assertEqual(int(a.polltree['height']),1)
            a.timeout.set('40');a.period.set('100')
            for sid in (1,2,3):a.sid.set(str(sid));a.add_row()
            self.assertEqual(len(a.rows),3);self.assertEqual(len(a.polltree.get_children()),3)
            a.bank.devices[1].inputs[0]=291
            a.connect();wait(lambda:a.transport is not None);a.start_poll()
            wait(lambda:all(t.success for t in a.task_model.tasks.values()))
            self.assertEqual(len(a.latest.items),3);self.assertEqual(len(a.results.get_children()),6)
            a.decimal_choice.set('2位');self.assertEqual(a.results.item(a.results.get_children()[0],'values')[6],'29.10')
            a.bank.devices[2].online=False
            wait(lambda:a.task_model.tasks[2].status=='响应超时')
            self.assertTrue(any(item[2] for item in a.latest.items.values()))
            self.assertIn('历史数据',[a.results.item(i,'values')[-1] for i in a.results.get_children()])
            a.bank.devices[2].online=True;wait(lambda:a.task_model.tasks[2].status=='执行成功')
            a.poll=False;a.polltree.selection_set('2');a.remove_row()
            self.assertEqual(set(a.task_model.tasks),{1,3});self.assertEqual(len(a.rows),2)
            a.task_model.tasks.clear();a.refresh_tasks();a.sid.set('1');a.start_poll();self.assertEqual(len(a.rows),1);a.poll=False
        finally:
            a.close()
            end=time.monotonic()+.3
            while time.monotonic()<end:
                try:a.update()
                except Exception:break
                time.sleep(.01)
