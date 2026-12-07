"""轮询任务与结果状态模型；与 Tk 和协议收发解耦。"""
from dataclasses import dataclass
from core.modbus_rtu import request

@dataclass
class Task:
    id: int
    config: tuple
    due: float=0
    success: int=0
    failure: int=0
    consecutive: int=0
    latency: float|None=None
    status: str='尚未通信'

class PollingTasks:
    def __init__(self): self.tasks={}; self.sequence=0
    @staticmethod
    def validate(config):
        sid,fc,address,count,period=config
        if fc not in (1,2,3,4):raise ValueError('自动轮询只允许 01/02/03/04 读取任务')
        request(sid,fc,address,count)
        if not 20<=period<=3600000:raise ValueError('周期须为 20..3600000 ms')
    def add(self,config):
        config=tuple(config); self.validate(config)
        if any(t.config==config for t in self.tasks.values()):raise ValueError('相同轮询任务已存在')
        self.sequence+=1; self.tasks[self.sequence]=Task(self.sequence,config); return self.sequence
    def edit(self,id,config):
        config=tuple(config); self.validate(config)
        if any(t.id!=id and t.config==config for t in self.tasks.values()):raise ValueError('相同轮询任务已存在')
        self.tasks[id]=Task(id,config)
    def remove(self,id):self.tasks.pop(id,None)
    def next_due(self,now):
        ready=[t for t in self.tasks.values() if t.due<=now]
        if not ready:return None
        task=min(ready,key=lambda t:(t.due,t.id)); task.due=now+task.config[4]/1000; return task
    def outcome(self,id,ok,latency=None,reason='响应超时'):
        if id not in self.tasks:return
        t=self.tasks[id]
        if ok:t.success+=1; t.latency=latency; t.status='执行成功'
        else:
            t.failure+=1; t.status=reason

class LatestResults:
    def __init__(self):self.items={}
    @staticmethod
    def key(req):return (req[0],req[1],int.from_bytes(req[2:4],'big'),int.from_bytes(req[4:6],'big'))
    def store(self,data,preset=False):self.items[self.key(data[0])]=[data,preset,False]
    def fail(self,req):
        key=self.key(req)
        if key in self.items:self.items[key][2]=True
