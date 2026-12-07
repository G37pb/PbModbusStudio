import unittest
from ui.polling import PollingTasks,LatestResults
from core.modbus_rtu import request
from core.slave import SlaveBank
from core.master import Master
from core.serial_transport import MemoryTransport

class PollingTests(unittest.TestCase):
    def test_append_duplicate_edit_delete(self):
        m=PollingTasks(); ids=[m.add((i,4,0,2,1000)) for i in (1,2,3)]
        self.assertEqual(len(m.tasks),3)
        with self.assertRaises(ValueError):m.add((1,4,0,2,1000))
        m.add((1,3,0,2,1000)); m.add((1,4,1,2,1000))
        m.edit(ids[1],(2,4,10,2,500)); m.remove(ids[1]); self.assertIn(ids[0],m.tasks);self.assertIn(ids[2],m.tasks)
    def test_no_writes(self):
        for fc in (5,6,15,16):
            with self.assertRaises(ValueError):PollingTasks().add((1,fc,0,1,1000))
    def test_period_schedule(self):
        m=PollingTasks();m.add((1,4,0,2,100));m.add((2,4,0,2,500));m.add((3,4,0,2,1000))
        self.assertEqual([m.next_due(0).config[0] for _ in range(3)],[1,2,3]);self.assertIsNone(m.next_due(.05)); self.assertEqual(m.next_due(.11).config[0],1)
    def test_status_recovery(self):
        m=PollingTasks();id=m.add((1,4,0,2,1000)); m.outcome(id,False);self.assertEqual(m.tasks[id].status,'响应超时');m.outcome(id,False);self.assertEqual(m.tasks[id].status,'响应超时');m.outcome(id,True,12.5); self.assertEqual(m.tasks[id].status,'执行成功')
        m.outcome(id,False,reason='CRC错误');self.assertEqual(m.tasks[id].status,'CRC错误')
    def test_real_simulated_transactions_and_stale(self):
        m=PollingTasks();bank=SlaveBank(); transport=MemoryTransport(bank); master=Master(transport); cache=LatestResults()
        for sid in (1,2,3):m.add((sid,4,0,2,100))
        visited=[]
        for _ in range(3):
            t=m.next_due(0);req=request(*t.config[:4]);values=master.transact(req,.05); visited.append(req[0]);m.outcome(t.id,True,master.times[-1]);cache.store((req,0,values,'INT16','ABCD',.1,''))
        self.assertEqual(visited,[1,2,3]);self.assertEqual(len(cache.items),3)
        req=request(2,4,0,2);bank.devices[2].online=False
        for _ in range(2):
            with self.assertRaises(TimeoutError):master.transact(req,.01)
            m.outcome(2,False);cache.fail(req)
        self.assertTrue(cache.items[cache.key(req)][2]);self.assertEqual(m.tasks[2].status,'响应超时');bank.devices[2].online=True
        values=master.transact(req,.05);m.outcome(2,True,master.times[-1]);cache.store((req,0,values,'INT16','ABCD',.1,''));self.assertFalse(cache.items[cache.key(req)][2]);self.assertEqual(m.tasks[2].status,'执行成功');transport.close()
