from core.bus_monitor import MonitorEngine
from core.passive_serial import PassiveSerial
from core.numbers import parse_int
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import threading, queue, time, csv
from datetime import datetime
from core.crc16 import crc16, seal, valid
from core.modbus_rtu import request, decode, FUNCTIONS, EXCEPTIONS, Framer
from core.serial_transport import ports, SerialTransport, MemoryTransport
from core.slave import SlaveBank, Device
from core.master import Master

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('PbModbus Studio · 工业通信调试'); self.geometry('1380x980'); self.minsize(1200,900); self.configure(bg='#191c22')
        self.events=queue.Queue(); self.jobs=queue.Queue(); self.stop=threading.Event(); self.bank=SlaveBank(); self.transport=None; self.controller=None; self.poll=False; self.rows=[]; self.records=[]; self.paused=False
        style=ttk.Style(self); style.theme_use('clam')
        for name in ('.','TFrame','TLabel','TLabelframe','TLabelframe.Label','TCheckbutton','TNotebook','TNotebook.Tab'):
            style.configure(name,background='#20242c',foreground='#e3e9f2',font=('Microsoft YaHei UI',10))
        style.configure('TButton',padding=7,background='#34445d',foreground='white'); style.configure('Treeview',background='#181e28',fieldbackground='#181e28',foreground='#dfeafa',rowheight=29); style.configure('Treeview.Heading',background='#303847',foreground='white'); style.map('Treeview',background=[('selected','#28577b')])
        style.configure('TEntry',fieldbackground='#283242',foreground='#edf3ff',insertcolor='white')
        style.configure('TCombobox',fieldbackground='#283242',foreground='#edf3ff')
        style.map('TCombobox',fieldbackground=[('readonly','#283242')],foreground=[('readonly','#edf3ff')])
        style.configure('TNotebook.Tab',background='#303847',foreground='#edf3ff')
        style.map('TNotebook.Tab',background=[('selected','#365477')],foreground=[('selected','white')])
        style.configure('Muted.TLabel',foreground='#94a6ba')
        style.configure('Value.TLabel',font=('Microsoft YaHei UI',24,'bold'),foreground='#78cbb7')
        style.configure('Status.TLabel',font=('Microsoft YaHei UI',12,'bold'),foreground='#e4b56d')
        style.configure('TNotebook.Tab',padding=(20,8))
        title=ttk.Frame(self,padding=(20,10)); title.pack(fill='x')
        ttk.Label(title,text='PbModbus Studio',font=('Microsoft YaHei UI',22,'bold')).pack(side='left')
        ttk.Label(title,text='工业通信调试台  /  MODBUS RTU',style='Muted.TLabel').pack(side='right')
        conn=ttk.LabelFrame(self,text='01  串口连接',padding=12); conn.pack(fill='x',padx=16)
        self.port=tk.StringVar(value='内存模拟（非真实硬件）'); self.portbox=ttk.Combobox(conn,textvariable=self.port,width=46,state='readonly'); self.portbox.grid(row=0,column=0,columnspan=2)
        self.baud=self.field(conn,'波特率','9600',0,2); self.bits=self.field(conn,'数据位','8',0,4); self.parity=self.field(conn,'校验 N/E/O','N',0,6); self.stops=self.field(conn,'停止位','1',0,8)
        ttk.Button(conn,text='刷新',command=self.refresh).grid(row=1,column=0); ttk.Button(conn,text='连接 / 断开',command=self.connect).grid(row=1,column=1)
        self.status=tk.StringVar(value='● 未连接')
        self.active_port=tk.StringVar(value='当前串口：—'); self.device_description=tk.StringVar(value='设备描述：未选择')
        self.mode_text=tk.StringVar(value='模式：主站')
        statusrow=ttk.Frame(conn); statusrow.grid(row=1,column=2,columnspan=8,sticky='ew',padx=12,pady=8)
        ttk.Label(statusrow,textvariable=self.status,style='Status.TLabel').pack(side='left',padx=(0,28))
        for var in (self.active_port,self.mode_text,self.device_description): ttk.Label(statusrow,textvariable=var).pack(side='left',padx=(0,24))
        self.portbox.bind('<<ComboboxSelected>>',lambda e:self.update_selection())
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill='both',expand=True,padx=16,pady=10)
        self.mp=ttk.Frame(self.tabs,padding=10); self.sp=ttk.Frame(self.tabs,padding=10); self.cp=ttk.Frame(self.tabs,padding=10)
        for page,name in ((self.mp,'主站 Master'),(self.sp,'从站 Slave'),(self.cp,'CRC16 / 报文分析')): self.tabs.add(page,text=name)
        self.master_ui(); self.slave_ui(); self.crc_ui()
        logs=ttk.LabelFrame(self,text='04  通信报文日志',padding=10); logs.pack(side='bottom',fill='x',padx=16,pady=(0,10),before=self.tabs)
        bar=ttk.Frame(logs); bar.pack(fill='x',pady=(0,8))
        for text,cmd in [('暂停 / 恢复显示',self.pause),('清空日志',self.clear),('复制选中报文',self.copy),('导出 TXT',lambda:self.export(False)),('导出 CSV',lambda:self.export(True))]: ttk.Button(bar,text=text,command=cmd).pack(side='left',padx=3)
        self.monitor=self.tree(logs,('时间','方向','完整 HEX 报文','长度','CRC','耗时 ms','解释'),height=2); self.monitor.pack(fill='x')
        self.monitor.column('完整 HEX 报文',width=460); self.monitor.column('时间',width=205)
        self.refresh(); self.protocol('WM_DELETE_WINDOW',self.close); threading.Thread(target=self.worker,daemon=True).start(); self.after(50,self.pump)
    def field(self,parent,label,value,row,col):
        ttk.Label(parent,text=label).grid(row=row,column=col,padx=6,pady=4); v=tk.StringVar(value=value); ttk.Entry(parent,textvariable=v,width=10).grid(row=row,column=col+1,padx=3); return v
    def tree(self,parent,cols,height=6):
        t=ttk.Treeview(parent,columns=cols,show='headings',height=height)
        for c in cols: t.heading(c,text=c,anchor='center'); t.column(c,width=120,stretch=True,anchor='center')
        return t
    def refresh(self):
        self.portmap={desc:p for p,desc in ports()}; self.portbox['values']=['内存模拟（非真实硬件）']+list(self.portmap)
    def update_selection(self):
        name=self.port.get()
        self.active_port.set('当前串口：'+self.portmap.get(name,'模拟通道' if name.startswith('内存') else '—'))
        self.device_description.set('设备描述：'+('内存模拟 · 非真实硬件' if name.startswith('内存') else name.split(' | ',1)[-1]))
    def connection_display(self,data):
        if isinstance(data,tuple):
            name,mode=data; self.active_port.set('当前串口：'+self.portmap.get(name,name.split(' | ')[0] if not name.startswith('内存') else '模拟通道'))
            self.device_description.set('设备描述：'+('内存模拟 · 非真实硬件' if name.startswith('内存') else name.split(' | ',1)[-1]))
            self.mode_text.set('模式：'+('从站' if mode==1 else '主站')); self.status.set('● 已连接')
        else:
            self.status.set(data); self.temperature.set('— ℃'); self.humidity.set('— %RH'); self.latency.set('— ms'); self.crc_status.set('等待接收')
    @staticmethod
    def format_value(value,unit=''):
        text=f'{value:.1f}' if isinstance(value,(float,int)) else str(value)
        return text+(' '+unit if unit else '')
    def render_result(self,data):
        req,a,vals,k,o,s,u=data; parsed=decode(vals,k,o,s); self.results.delete(*self.results.get_children())
        pair=k in ('UINT32','INT32','FLOAT32')
        for i,v in enumerate(vals):
            address=a+i; number=(30001 if req[1]==4 else 40001)+address if req[1] in (3,4) else '位地址'
            # 温湿度语义仅在 EID041 兼容的 16 位、0.1 倍率读数上应用。
            sensor=req[1] in (3,4) and address in (0,1) and k in ('INT16','UINT16') and s==0.1 and not u
            if sensor:
                value=(v-65536 if address==0 and v>=32768 else v)*.1
                text=self.format_value(value,'℃' if address==0 else '%RH')
            elif isinstance(parsed,list):
                index=i//2 if pair else i
                text=self.format_value(parsed[index],u) if (not pair or i%2==0) and index<len(parsed) else '—'
            else: text=str(parsed) if i==0 else '—'
            self.results.insert('','end',values=(req[0],f'0x{address:04X}',number,f'{v:04X}',v,v-65536 if v>=32768 else v,text))
        self.temperature.set('— ℃'); self.humidity.set('— %RH')
        if req[1] in (3,4) and k in ('INT16','UINT16') and s==.1:
            for address,var,unit in ((0,self.temperature,'℃'),(1,self.humidity,'%RH')):
                if a<=address<a+len(vals):
                    value=vals[address-a]; value=value-65536 if address==0 and value>=32768 else value
                    var.set(self.format_value(value*.1,unit))
        self.sample_source.set(f'当前结果 · 从机 {req[0]} / 功能码 {req[1]:02X} / 零基地址 0x{a:04X} · 温湿度按 EID041 0000/0001、0.1 倍率解释')
    def connect(self):
        self.jobs.put(('disconnect',None) if self.transport else ('connect',(self.port.get(),int(self.baud.get()),int(self.bits.get()),self.parity.get().upper(),float(self.stops.get()),self.tabs.index('current'))))
    def master_ui(self):
        p=self.mp
        middle=ttk.Frame(p); middle.pack(fill='x',pady=(0,10))
        cards=ttk.Frame(middle); cards.pack(side='right',fill='y',padx=(14,0))
        self.temperature=tk.StringVar(value='— ℃'); self.humidity=tk.StringVar(value='— %RH')
        self.latency=tk.StringVar(value='— ms'); self.crc_status=tk.StringVar(value='等待接收')
        for col,(label,var) in enumerate((('当前温度',self.temperature),('当前湿度',self.humidity),('最近响应时间',self.latency),('CRC 状态',self.crc_status))):
            cards.columnconfigure(col%2,weight=1)
            card=ttk.LabelFrame(cards,text=label,padding=(12,8)); card.grid(row=col//2,column=col%2,sticky='nsew',padx=4,pady=4)
            ttk.Label(card,textvariable=var,style='Value.TLabel' if col<2 else 'Status.TLabel').pack(anchor='w')
        self.sample_source=tk.StringVar(value='尚无采样 · 温湿度对应 EID041 的 0000 / 0001，单位固定为 ℃ / %RH')
        ttk.Label(p,textvariable=self.sample_source,style='Muted.TLabel').pack(anchor='w',pady=(0,8))
        params=ttk.LabelFrame(middle,text='02  主站请求参数',padding=10); params.pack(side='left',fill='both',expand=True)
        f=ttk.Frame(params); f.pack(fill='x')
        self.sid=self.field(f,'从机地址','1',0,0); self.fc=self.field(f,'功能码 (十进制)','4',0,2); self.addr=self.field(f,'零基地址','0',0,4); self.qty=self.field(f,'数量','2',0,6)
        self.period=self.field(f,'周期 ms','1000',1,0); self.timeout=self.field(f,'超时 ms','1000',1,2); self.retry=self.field(f,'重试','0',1,4); self.values=self.field(f,'写入值 逗号分隔','253,453',1,6)
        b=ttk.Frame(params); b.pack(fill='x',pady=(8,0))
        for name,cmd in [('单次执行',self.execute),('开始轮询',self.start_poll),('停止轮询',lambda:setattr(self,'poll',False)),('加入多从机轮询表',self.add_row),('删除选中轮询项',self.remove_row),('EID041 资料状态',self.preset)]: ttk.Button(b,text=name,command=cmd).pack(side='left',padx=2)
        ttk.Label(p,text='协议地址从 0 开始；保持寄存器显示编号 = 40001 + 地址，输入寄存器 = 30001 + 地址。写操作逐次确认，禁止轮询写入。').pack(anchor='w')
        self.polltree=self.tree(p,('从机','功能码','零基地址','数量','周期 ms'),height=1); self.polltree.pack(fill='x',pady=(8,10))
        resultgroup=ttk.LabelFrame(p,text='03  寄存器结果',padding=10); resultgroup.pack(fill='both',expand=True)
        f=ttk.Frame(resultgroup); f.pack(fill='x',pady=(0,8)); self.kind=tk.StringVar(value='INT16'); self.order=tk.StringVar(value='ABCD')
        ttk.Combobox(f,textvariable=self.kind,values=['HEX','UINT16','INT16','二进制','UINT32','INT32','FLOAT32'],width=12,state='readonly').pack(side='left'); ttk.Combobox(f,textvariable=self.order,values=['ABCD','BADC','CDAB','DCBA'],width=9,state='readonly').pack(side='left')
        self.scale=self.field(f,'倍率','0.1',0,2) if False else tk.StringVar(value='0.1'); self.unit=tk.StringVar(value='')
        for label,var in [('倍率',self.scale),('单位',self.unit)]: ttk.Label(f,text=label).pack(side='left',padx=5); ttk.Entry(f,textvariable=var,width=8).pack(side='left')
        self.results=self.tree(resultgroup,('从机','零基地址','显示编号','HEX','UINT16','INT16','解析结果'),height=3); self.results.pack(fill='both',expand=True,pady=5)
        self.stats=tk.StringVar(value='尚未通信'); ttk.Label(resultgroup,textvariable=self.stats,style='Muted.TLabel').pack(anchor='w',pady=(5,0))
    def params(self): return (parse_int(self.sid.get()),parse_int(self.fc.get()),parse_int(self.addr.get()),parse_int(self.qty.get()))
    def execute(self):
        try:
            sid,fc,a,n=self.params(); vals=[parse_int(v.strip()) for v in self.values.get().split(',')] if fc in (5,6,15,16) else None; req=request(sid,fc,a,n,vals)
            if vals is not None and not messagebox.askyesno('确认真实设备写入',f'从机 {sid}，零基地址 {a}\n完整报文：{req.hex(" ").upper()}\n仅连接一个待配置设备。确认发送？'): return
            self.enqueue(req,a)
        except Exception as e: messagebox.showerror('参数错误',str(e))
    def enqueue(self,req,a): self.jobs.put(('request',(req,a,float(self.timeout.get())/1000,int(self.retry.get()),self.kind.get(),self.order.get(),float(self.scale.get()),self.unit.get())))
    def add_row(self):
        try:
            row=(*self.params(),max(20,int(self.period.get()))); request(*row[:4]); self.rows.append(row); self.polltree.insert('', 'end',values=row)
        except Exception as e: messagebox.showerror('参数错误',str(e))
    def remove_row(self):
        for item in self.polltree.selection(): self.rows.pop(self.polltree.index(item)); self.polltree.delete(item)
    def start_poll(self):
        try:
            rows=self.rows or [(*self.params(),max(20,int(self.period.get()))) ]
            if any(r[1] not in (1,2,3,4) for r in rows): raise ValueError('自动轮询仅允许读取功能码')
            self.poll=True; self.schedule=list(rows); self.due=[0]*len(rows); self.cycle_start=time.monotonic(); self.seen=set(); self.tick()
        except Exception as e: messagebox.showerror('轮询参数',str(e))
    def tick(self):
        if not self.poll:return
        now=time.monotonic()
        if self.jobs.qsize()<1:
            for i,r in enumerate(self.schedule):
                if now>=self.due[i]:
                    self.enqueue(request(*r[:4]),r[2]); self.due[i]=now+r[4]/1000; self.seen.add(i)
                    if len(self.seen)==len(self.schedule): self.cycle_ms=(now-self.cycle_start)*1000; self.cycle_start=now; self.seen.clear()
                    break
        self.after(20,self.tick)
    def preset(self):
        self.sid.set('1'); self.fc.set('4'); self.addr.set('0'); self.qty.set('2'); self.kind.set('INT16'); self.scale.set('0.1')
        if not messagebox.askyesno('EID041-G01 已核对预设','已应用：1 / 9600 / 8N1，04 读取 0000 起 2 个寄存器。\n温度 INT16 补码 ×0.1℃，湿度 UINT16 ×0.1%RH。\n地址寄存器 0x000A，修改后重新上电生效。\n是否打开地址修改预览？（此步不会发送）'): return
        old=simpledialog.askinteger('旧地址','当前从机地址（1..247）',minvalue=1,maxvalue=247)
        if old is None:return
        new=simpledialog.askinteger('新地址','新从机地址（1..247；标准 RTU 单播范围）',minvalue=1,maxvalue=247)
        if new is None:return
        req=request(old,6,0x000A,values=[new])
        if messagebox.askyesno('确认修改地址',f'仅连接一个待配置从机！\n旧地址：{old} → 新地址：{new}\n保持寄存器：0x000A；功能码：06\n完整 HEX：{req.hex(" ").upper()}\n修改后需手动重新上电。确认发送？'):
            self.enqueue(req,0x000A)
    def slave_ui(self):
        p=self.sp; ttk.Label(p,text='同一串口模拟多个从机；在此页连接后进入从站模式。编辑在锁保护下立即生效。').pack(anchor='w')
        f=ttk.Frame(p); f.pack(fill='x',pady=8); self.ds=self.field(f,'从机 ID','1',0,0); self.da=self.field(f,'零基地址','0',0,2); self.dv=self.field(f,'值','253',0,4)
        self.table=tk.StringVar(value='输入寄存器'); ttk.Combobox(f,textvariable=self.table,values=['线圈','离散输入','保持寄存器','输入寄存器'],state='readonly',width=12).grid(row=1,column=0,columnspan=2)
        ttk.Button(f,text='添加从机',command=self.add_device).grid(row=1,column=2); ttk.Button(f,text='应用数据 / 状态',command=self.edit_device).grid(row=1,column=3)
        self.online=tk.BooleanVar(value=True); self.enabled=tk.BooleanVar(value=False); ttk.Checkbutton(f,text='在线',variable=self.online).grid(row=1,column=4); ttk.Checkbutton(f,text='启用故障注入',variable=self.enabled).grid(row=1,column=5)
        self.fault=tk.StringVar(value='正常响应'); ttk.Combobox(p,textvariable=self.fault,values=['正常响应','完全不响应','延迟响应','CRC 错误','错误功能码','错误从机地址','截断响应帧','Modbus 异常响应','概率丢弃'],state='readonly').pack(anchor='w')
        f=ttk.Frame(p); f.pack(fill='x'); self.delay=self.field(f,'延迟 ms','500',0,0); self.drop=self.field(f,'丢弃概率 0..1','0.5',0,2); self.exc=self.field(f,'异常码','2',0,4)
        self.devtable=self.tree(p,('从机','在线','故障启用','故障','保持寄存器前8','输入寄存器前8'),height=8); self.devtable.pack(fill='both',expand=True,pady=10); self.show_devices()
    def add_device(self):
        try:
            sid=int(self.ds.get()); assert 1<=sid<=247
            with self.bank.lock: self.bank.devices.setdefault(sid,Device())
            self.show_devices()
        except Exception as e: messagebox.showerror('参数错误',str(e))
    def edit_device(self):
        try:
            sid=int(self.ds.get()); a=parse_int(self.da.get()); v=parse_int(self.dv.get()); delay=float(self.delay.get())/1000; drop=float(self.drop.get()); exc=int(self.exc.get())
            if not 0<=a<=65535 or not 0<=v<=65535 or not 0<=drop<=1 or not 0<=delay<=60 or not 1<=exc<=255:raise ValueError('数值超出范围')
            with self.bank.lock:
                d=self.bank.devices[sid]; table={'线圈':d.coils,'离散输入':d.discrete,'保持寄存器':d.holding,'输入寄存器':d.inputs}[self.table.get()]
                if self.table.get() in ('线圈','离散输入') and v not in (0,1): raise ValueError('位数据只能为 0/1')
                table[a]=v; d.online=self.online.get(); d.fault_enabled=self.enabled.get(); d.fault=self.fault.get(); d.delay=delay; d.drop=drop; d.exception=exc
            self.show_devices()
        except Exception as e: messagebox.showerror('参数错误',str(e))
    def show_devices(self):
        self.devtable.delete(*self.devtable.get_children())
        with self.bank.lock:
            for sid,d in self.bank.devices.items(): self.devtable.insert('','end',values=(sid,d.online,d.fault_enabled,d.fault,d.holding[:8],d.inputs[:8]))
    def crc_ui(self):
        self.hexinput=tk.Text(self.cp,height=5,bg='#171d27',fg='#b7d9ff',insertbackground='white'); self.hexinput.pack(fill='x'); self.hexinput.insert('1.0','01 04 00 00 00 02')
        ttk.Button(self.cp,text='计算 CRC / 生成帧 / 分析',command=self.analyze).pack(anchor='w',pady=10); self.analysis=tk.StringVar(); ttk.Label(self.cp,textvariable=self.analysis,wraplength=1000).pack(anchor='w')
    def analyze(self):
        try:
            b=bytes.fromhex(self.hexinput.get('1.0','end')); assert b
            self.analysis.set(f'CRC16 = 0x{crc16(b):04X}；线上 CRC = {crc16(b).to_bytes(2,"little").hex(" ").upper()}\n完整帧：{seal(b).hex(" ").upper()}\n按完整帧解析：地址 {b[0]}，功能码 {b[1] if len(b)>1 else "?"}，{FUNCTIONS.get(b[1]&127,"未知") if len(b)>1 else ""}\n数据字段 {b[2:-2].hex(" ")}；校验字段 {b[-2:].hex(" ")}；CRC {"正确" if valid(b) else "错误/尚未附加"}；长度 {len(b)}')
        except Exception as e: self.analysis.set('HEX 输入错误：'+str(e))
    def log(self,direction,data,ms): self.events.put(('log',(direction,data,ms)))
    def worker(self):
        slaveframer=Framer(False)
        while not self.stop.is_set():
            cmd=None
            try:
                try: cmd,arg=self.jobs.get(timeout=.01)
                except queue.Empty:
                    if self.transport and getattr(self,'mode',0)==2:
                        self.bus_engine.feed(self.transport.read());self.bus_engine.tick()
                    if self.transport and getattr(self,'mode',0)==1 and not getattr(self,'role_blocked',False):
                        for req in slaveframer.feed(self.transport.read()):
                            self.log('RX',req,0); self.events.put(('slave_activity',(req[0],None,False))); res,delay=self.bank.handle(req)
                            if res and not self.stop.wait(delay) and not getattr(self,'role_blocked',False):
                                self.transport.write(res); self.log('TX',res,delay*1000); self.events.put(('slave_activity',(req[0],True,len(res)>1 and bool(res[1]&128))))
                    continue
                if cmd=='reset_data':
                    self.events.put(('reset_done',arg));continue
                if cmd=='disconnect':
                    if getattr(self,'mode',0)==2 and self.bus_engine:self.bus_engine.finish('stopped')
                    self.controller=None
                    if self.transport: self.transport.close()
                    self.transport=None; self.events.put(('status','● 未连接')); continue
                if cmd=='connect':
                    name,baud,bits,parity,stops,mode=arg[:6]
                    mode=mode if mode in (1,2) else 0
                    if self.transport:self.transport.close()
                    self.transport=None;self.controller=None
                    if getattr(self,'desired_monitor',False) and mode!=2:
                        self.events.put(('status','Role transition cancelled old connection'));continue
                    if mode==2 and (getattr(self,'monitor_stop_requested',False) or not getattr(self,'desired_monitor',True)):
                        self.events.put(('status','Monitor connection cancelled'));continue
                    self.mode=mode;slaveframer=Framer(False)
                    if mode==2:
                        if name.startswith('内存'):raise ValueError('Monitor requires a passive receive endpoint')
                        self.bus_engine=MonitorEngine(baud,bits,parity,stops,wait=arg[6] if len(arg)>6 else .1,usb_tolerance=arg[7] if len(arg)>7 else .06)
                        self.transport=PassiveSerial(self.portmap[name],baud,bits,parity,stops)
                        if getattr(self,'monitor_stop_requested',False):
                            self.transport.close();self.transport=None;self.bus_engine.finish('stopped')
                            self.events.put(('status','Monitor connection cancelled'));continue
                    else:
                        self.transport=MemoryTransport(self.bank) if name.startswith('内存') else SerialTransport(self.portmap[name],baud,bits,parity,stops)
                        self.controller=Master(self.transport,self.log,lambda *args:self.events.put(('diagnostic',args)),lambda *args:self.events.put(('progress',args)),cancelled=lambda:getattr(self,'role_blocked',False) or self.stop.is_set())
                        self.transport.cancelled=self.controller.cancelled
                    self.role_blocked=False
                    self.events.put(('status',(name,mode)))
                if cmd=='request':
                    if not self.transport or self.mode!=0 or getattr(self,'role_blocked',False): raise ValueError('请先在主站页连接串口')
                    req,a,timeout,retry,kind,order,scale,unit=arg[:8]
                    task_id=arg[8] if len(arg)>8 else None
                    self.events.put(('operation',(req,a,task_id)))
                    if not .01<=timeout<=60 or not 0<=retry<=10: raise ValueError('超时应为 10..60000ms，重试 0..10')
                    before_crc=self.controller.stats['CRC错误']
                    try:
                        vals=self.controller.transact(req,timeout,retry)
                    except Exception as exc:
                        from core.modbus_rtu import ExceptionResponse
                        reason=getattr(exc,'result','串口错误' if isinstance(exc,OSError) and not isinstance(exc,TimeoutError) else '帧格式错误')
                        self.events.put(('task_outcome',(task_id,req,False,None,reason))); raise
                    self.events.put(('task_outcome',(task_id,req,True,self.controller.times[-1],'')))
                    self.events.put(('result',(req,a,vals,kind,order,scale,unit)))
            except Exception as e:
                if cmd=='request' and hasattr(self,'inflight'):self.inflight=False
                if isinstance(e,OSError) and not isinstance(e,TimeoutError):
                    if getattr(self,'mode',0)==2 and self.bus_engine:self.bus_engine.finish('disconnected')
                    if self.transport: self.transport.close()
                    self.transport=None; self.events.put(('status','● 串口断开 / 设备拔出'))
                self.events.put(('error',str(e)))
        if getattr(self,'mode',0)==2 and self.bus_engine:self.bus_engine.finish('stopped')
        if self.transport: self.transport.close()
    def pump(self):
        for _ in range(200):
            try: kind,data=self.events.get_nowait()
            except queue.Empty: break
            if kind=='diagnostic':
                self.diagnostic_display(data)
            elif kind=='progress':
                self.progress_display(data)
            elif kind=='slave_activity':
                if hasattr(self,'slave_activity'):self.slave_activity(data)
            elif kind=='reset_done':
                self.finish_reset(data)
            elif kind=='task_outcome':
                if hasattr(self,'task_outcome'):self.task_outcome(data)
            elif kind=='operation':
                if hasattr(self,'operation_display'): self.operation_display(data)
            elif kind=='status': self.connection_display(data)
            elif kind=='error':
                self.stats.set(data); self.on_ui_error(data) if hasattr(self,'on_ui_error') else None; self.crc_status.set('通信失败'); self.temperature.set('— ℃'); self.humidity.set('— %RH')
            elif kind=='log':
                direction,b,ms=data; fc=b[1] if len(b)>1 else 0; row=(datetime.now().isoformat(sep=' ',timespec='seconds'),direction,b.hex(' ').upper(),len(b),'正确' if valid(b) else '错误',f'{ms:.2f}',FUNCTIONS.get(fc&127,'未知')+(' / '+EXCEPTIONS.get(b[2],'未知异常') if fc&128 and len(b)>2 else ''))
                if direction=='RX':
                    self.crc_status.set('正确 ✓' if valid(b) else '错误'); self.latency.set(f'{ms:.1f} ms')
                self.records.append(row); self.records=self.records[-20000:]
                if not self.paused:
                    self.monitor.insert('','end',values=row,tags=('bad' if not valid(b) else direction,))
                    if len(self.monitor.get_children())>500: self.monitor.delete(self.monitor.get_children()[0])
                    self.monitor.yview_moveto(1)
            elif kind=='result':
                self.render_result(data)
                self.refresh_statistics()
        self.after(50,self.pump)
    def pause(self): self.paused=not self.paused
    def clear(self): self.monitor.delete(*self.monitor.get_children()); self.records.clear()
    def copy(self):
        self.clipboard_clear(); self.clipboard_append('\n'.join(self.monitor.item(i,'values')[2] for i in self.monitor.selection()))
    def export(self,csvmode):
        path=filedialog.asksaveasfilename(defaultextension='.csv' if csvmode else '.txt')
        if path:
            with open(path,'w',encoding='utf-8-sig',newline='') as f:
                if csvmode: w=csv.writer(f); w.writerow(self.monitor['columns']); w.writerows(self.records)
                else: f.write('\n'.join('\t'.join(map(str,r)) for r in self.records))
    def close(self):
        self.poll=False; self.stop.set(); self.after(100,self.wait_close)
    def wait_close(self):
        if self.transport:
            try: self.transport.close()
            except Exception: pass
        for timer in self.tk.call('after','info'):
            self.after_cancel(timer)
        self.destroy()
