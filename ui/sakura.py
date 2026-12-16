from .bus_monitor import BusMonitorUI
from core.numbers import parse_int
import tkinter as tk
from tkinter import ttk, messagebox
import queue, threading, math
from .main_window import App as Legacy
from .theme import COLORS as C, apply
from .polling import PollingTasks, LatestResults
from .scrolling import ScrollPage, WheelRouter, Tooltip
from .tools_pages import ToolsPages
from core.slave import SlaveBank
from core.serial_transport import MemoryTransport
from core.modbus_rtu import decode, FUNCTIONS

class StripeTree(ttk.Treeview):
    def insert(self,*args,**kwargs):
        if not kwargs.get('tags'): kwargs['tags']=('even' if len(self.get_children())%2==0 else 'odd',)
        return super().insert(*args,**kwargs)

class App(BusMonitorUI,ToolsPages,Legacy):
    def __init__(self):
        tk.Tk.__init__(self); self.title('PbModbus Studio - 工业通信调试'); self.geometry('1440x1000'); self.minsize(1040,650); self.configure(bg=C['bg'])
        self.events=queue.Queue(); self.jobs=queue.Queue(); self.stop=threading.Event(); self.bank=SlaveBank(); self.transport=None; self.controller=None; self.poll=False; self.rows=[]; self.records=[]; self.paused=False; self.preset_enabled=False; self.pending=False
        self.task_model=PollingTasks(); self.latest=LatestResults(); self.inflight=False; self.poll_timer=None; self.resetting=False; self.closing_connection=False; self.history_keys=set()
        apply(self); self.brand()
        conn=self.panel(self,'▣  串口管理'); conn.pack(fill='x',padx=16,pady=(0,8)); row=ttk.Frame(conn); row.pack(fill='x')
        self.port=tk.StringVar(value='内存模拟（非真实硬件）'); self.portbox=ttk.Combobox(row,textvariable=self.port,width=35,state='readonly'); self.portbox.grid(row=0,column=0,padx=(0,12))
        self.serial_heading=conn.winfo_children()[0]
        self.config_widgets=[self.portbox]
        for col,(label,name,value,values) in enumerate([('波特率','baud','9600',['4800','9600','19200','38400','57600','115200']),('数据位','bits','8',['7','8']),('校验','parity','N',['N','E','O']),('停止位','stops','1',['1','1.5','2'])]):
            ttk.Label(row,text=label).grid(row=0,column=1+col*2,padx=8); var=tk.StringVar(value=value); setattr(self,name,var); box=ttk.Combobox(row,textvariable=var,values=values,width=9,state='readonly'); box.grid(row=0,column=2+col*2); self.config_widgets.append(box)
        bar=ttk.Frame(conn); bar.pack(fill='x',pady=(8,0)); self.refresh_button=ttk.Button(bar,text='扫描串口',command=self.refresh); self.refresh_button.pack(side='left',padx=(0,12)); Tooltip(self.refresh_button,"重新扫描电脑当前可用的COM串口设备。")
        self.connect_button=ttk.Button(bar,text='♧  连接 / 断开',style='Primary.TButton',command=self.connect); self.connect_button.pack(side='left')
        self.serial_action_bar=bar
        self.status=tk.StringVar(value='● 未连接'); self.active_port=tk.StringVar(); self.device_description=tk.StringVar(value='默认不连接，不自动发送'); self.mode_text=tk.StringVar(value='模式：主站')
        for var in (self.status,self.active_port,self.mode_text,self.device_description): ttk.Label(bar,textvariable=var,style='Status.TLabel' if var is self.status else 'Muted.TLabel').pack(side='left',padx=12)
        nav=ttk.Frame(self); nav.pack(fill='x',padx=16,pady=(0,6)); self.nav=[]
        self.tabs=ttk.Notebook(self); self.tabs.pack_forget()
        # 页面由独立导航控制，避免 ttk 原生标签选中时下沉缩小。
        self.body=ttk.Frame(self); self.body.pack(fill='both',expand=True,padx=16)
        self.pages=[ScrollPage(self.body,C['bg']) for _ in range(5)]
        self.pages[4].fit_height=True
        self.mp,self.sp,self.cp,self.ap,self.bp=[p.content for p in self.pages]
        self.wheel_router=WheelRouter(self)
        for i,(page,label) in enumerate(zip((self.mp,self.sp,self.cp,self.ap,self.bp),('▣  主站 Master','⑂  从站 Slave','⊕  CRC16','⌘  报文分析','◉  Monitor 监听'))):
            self.tabs.add(ttk.Frame(self.tabs),text=label)
            button=tk.Button(nav,text=label,bd=1,relief='flat',command=lambda n=i:self.select_page(n),cursor='hand2'); button.pack(side='left',anchor='s',padx=(0,5)); self.nav.append(button)
        self.master_ui(); self.slave_ui(); self.crc_ui(); self.analysis_ui(); self.monitor_ui()
        logs=self.panel(self,'▥  通信报文日志'); logs.pack(side='bottom',fill='x',padx=16,pady=(5,8),before=self.body)
        self.common_logs=logs.master
        toolbar=ttk.Frame(logs); toolbar.pack(fill='x',pady=(0,6))
        for label,cmd in [('Ⅱ 暂停 / 恢复显示',self.pause),('▤ 清空日志',self.clear),('▣ 复制选中报文',self.copy),('⇥ 导出 TXT',lambda:self.export(False)),('⇥ 导出 CSV',lambda:self.export(True))]: ttk.Button(toolbar,text=label,command=cmd).pack(side='left',padx=(0,8))
        self.monitor=self.tree(logs,('时间','方向','完整 HEX 报文','长度','CRC','耗时 ms','解释'),2); self.monitor.pack(fill='x'); self.monitor.column('时间',width=165); self.monitor.column('完整 HEX 报文',width=420); self.monitor.column('解释',width=230)
        self.monitor.tag_configure('TX',background=C['tx']); self.monitor.tag_configure('RX',background=C['rx']); self.monitor.tag_configure('bad',background='#FDE9E9'); self.monitor.tag_configure('timeout',background='#FFF1DE'); self.monitor.configure(style='Log.Treeview'); ttk.Style(self).configure('Log.Treeview',font=('Consolas',10),rowheight=31)
        self.monitor.bind('<Double-1>',self.detail);self.install_log_menu()
        ttk.Style(self).configure('Status.TLabel',foreground=C['muted'])
        self.refresh_tasks(); self.redraw_results()
        self.refresh(); self.select_page(0); self.protocol('WM_DELETE_WINDOW',self.close); threading.Thread(target=self.worker,daemon=True).start(); self.after(50,self.pump)
    def brand(self):
        # Preserve the public brand artwork on every page; never borrow its height.
        scale=max(.75,float(self.tk.call('tk','scaling'))/(96/72))
        self.brand_scale=scale
        height=math.ceil(90*scale)
        frame=self.brand_frame=tk.Frame(self,height=height,bg='#FFF0F7')
        frame.pack(fill='x',pady=(0,6));frame.pack_propagate(False)
        canvas=self.brand_canvas=tk.Canvas(frame,height=height,bg='#FFF0F7',highlightthickness=0)
        canvas.pack(fill='both',expand=True)
        def paint(event):
            canvas.delete('all');w=event.width
            for n in range(3):
                points=[w*.55,90*scale]+[v for x in range(int(w*.55),w+30,20) for v in (x,(35+n*14+22*math.sin(x/(125*scale)+n))*scale)]+[w,90*scale]
                canvas.create_polygon(points,fill=['#FBE4EF','#F8DBE9','#F4D2E3'][n],smooth=True,outline='',tags='brand_background')
            coords=(30,20,66,20,72,26,72,62,66,68,30,68,24,62,24,26)
            canvas.create_polygon(*(v*scale for v in coords),fill=C['primary'],smooth=True,tags='brand_logo')
            canvas.create_line(*(v*scale for v in (36,54,48,32,60,54,36,54)),fill='white',width=2*scale,tags='brand_logo')
            for x,y in ((36,54),(48,32),(60,54)):
                canvas.create_oval((x-3)*scale,(y-3)*scale,(x+3)*scale,(y+3)*scale,fill='white',outline='',tags='brand_logo')
            title=canvas.create_text(90*scale,29*scale,text='PbModbus Studio',font=('Segoe UI',26,'bold'),fill=C['text'],anchor='w',tags='brand_title')
            subtitle=canvas.create_text(92*scale,64*scale,text='串口管理 · Modbus 通信调试 · 报文分析 · 工业设备联调',font=('Microsoft YaHei UI',10),fill=C['text'],anchor='w',tags='brand_subtitle')
            box=canvas.bbox(title)
            if box[1]<8*scale:canvas.move(title,0,8*scale-box[1])
            title_box=canvas.bbox(title);sub_box=canvas.bbox(subtitle)
            if sub_box[1]<title_box[3]+4*scale:canvas.move(subtitle,0,title_box[3]+4*scale-sub_box[1])
            for x,h in ((w-140*scale,26),(w-115*scale,44),(w-86*scale,32),(w-55*scale,65),(w-35*scale,65)):
                canvas.create_rectangle(x,(85-h)*scale,x+14*scale,85*scale,fill='#EDB9D0',outline='',tags='brand_background')
            required=math.ceil(max(90*scale,canvas.bbox('brand_subtitle')[3]+8*scale))
            if int(frame.cget('height'))!=required:frame.configure(height=required);canvas.configure(height=required)
        canvas.bind('<Configure>',paint)
    def panel(self,parent,title):
        outer=tk.Frame(parent,bg=C['bg'])
        canvas=tk.Canvas(outer,bg=C['bg'],highlightthickness=0); canvas.place(relwidth=1,relheight=1)
        def border(event):
            w,h=event.width,event.height; r=10
            canvas.delete('all'); canvas.create_polygon(r,1,w-r,1,w-1,1,w-1,r,w-1,h-r,w-1,h-1,w-r,h-1,r,h-1,1,h-1,1,h-r,1,r,1,1,fill=C['panel'],outline=C['border'],smooth=True,width=1)
        outer.bind('<Configure>',border)
        p=ttk.Frame(outer); p.pack(fill='both',expand=True,padx=12,pady=6)
        ttk.Label(p,text=title,font=('Microsoft YaHei UI',11,'bold')).pack(anchor='w',pady=(0,5))
        p.pack=outer.pack
        return p
    def select_page(self,index):
        if index==4:
            self.desired_monitor=True
            if self.transport and getattr(self,'mode',0)!=2:self.stop_monitor()
            elif self.pending:self.role_blocked=True
        elif index in (0,1):
            was_monitor=getattr(self,'desired_monitor',False)
            self.desired_monitor=False
            if (self.transport and getattr(self,'mode',0)==2) or (self.pending and was_monitor):self.stop_monitor()
        if hasattr(self,'common_logs'):
            if index==4:self.common_logs.pack_forget()
            elif not self.common_logs.winfo_manager():self.common_logs.pack(side='bottom',fill='x',padx=16,pady=(5,8),before=self.body)
        if hasattr(self,'serial_action_bar'):
            if index==4:self.serial_action_bar.pack_forget()
            elif not self.serial_action_bar.winfo_manager():self.serial_action_bar.pack(fill='x',pady=(8,0))
        if index!=4 and hasattr(self,'serial_heading') and not self.serial_heading.winfo_manager():self.serial_heading.pack(anchor='w',pady=(0,5),before=self.serial_heading.master.winfo_children()[1])
        self.tabs.select(index)
        for i,page in enumerate(self.pages):
            page.pack_forget()
            self.nav[i].configure(bg=C['primary'] if i==index else '#FFF0F6',fg='white' if i==index else C['text'],font=('Microsoft YaHei UI',11 if i==index else 10,'bold' if i==index else 'normal'),padx=22 if i==index else 18,pady=10 if i==index else 7)
        self.pages[index].pack(fill='both',expand=True)
        self.after_idle(self.pages[index].resize)
        if not self.transport:self.mode_text.set('通信角色：未运行')
    def tree(self,parent,cols,height=4):
        t=StripeTree(parent,columns=cols,show='headings',height=height)
        for col in cols: t.heading(col,text=col,anchor='center'); t.column(col,width=110,minwidth=45,anchor='center',stretch=True)
        t.tag_configure('even',background='white'); t.tag_configure('odd',background=C['alternate'])
        return t
    def master_ui(self):
        p=self.mp; params=self.panel(p,'⚙  主站参数与操作'); params.pack(fill='x')
        f=ttk.Frame(params); f.pack(fill='x')
        self.sid=self.field(f,'从机地址','1',0,0); self.fc=self.field(f,'功能码（十进制）','4',0,2); self.addr=self.field(f,'零基地址','0',0,4); self.qty=self.field(f,'数量','2',0,6)
        self.period=self.field(f,'周期 ms','1000',1,0); self.timeout=self.field(f,'超时 ms','1000',1,2); self.retry=self.field(f,'重试','0',1,4); self.values=self.field(f,'写入值 逗号分隔','253,453',1,6)
        buttons=ttk.Frame(params); buttons.pack(fill='x',pady=(6,7))
        for i,(name,cmd) in enumerate([('▶ 单次执行',self.execute),('↻ 开始轮询',self.start_poll),('□ 停止轮询',self.stop_polling),('▱ 加入多从机轮询表',self.add_row),('▤ 删除选中轮询项',self.remove_row),('▧ EID041 资料状态',self.preset),('↺ 重置数据',self.reset_dialog)]): ttk.Button(buttons,text=name,command=cmd,style='Primary.TButton' if i==0 else 'TButton').pack(side='left',padx=(0,8))
        tk.Label(params,text='ⓘ 协议地址从 0 开始；04 输入寄存器 = 30001 + 地址；03 保持寄存器 = 40001 + 地址。写操作逐次确认。',bg='#FBE3ED',fg=C['text'],anchor='w',padx=10,pady=5).pack(fill='x')
        self.task_count=tk.StringVar(value='多从机轮询管理 · 0 个任务')
        ttk.Label(params,textvariable=self.task_count,font=('Microsoft YaHei UI',10,'bold')).pack(anchor='w',pady=(8,3))
        self.empty_hint=tk.StringVar(value='暂无轮询任务，请添加任务或直接开始轮询。')
        self.empty_label=ttk.Label(params,textvariable=self.empty_hint,style='Muted.TLabel'); self.empty_label.pack(anchor='w')
        tablebox=ttk.Frame(params); self.task_tablebox=tablebox; tablebox.pack(fill='x',pady=(4,0))
        self.polltree=self.tree(tablebox,('从机','功能码','零基地址','数量','周期 ms','最近响应 ms','成功次数','失败次数','最近通信结果'),5)
        self.polltree.pack(side='left',fill='x',expand=True)
        ttk.Scrollbar(tablebox,orient='vertical',command=self.polltree.yview).pack(side='right',fill='y')
        self.polltree.configure(yscrollcommand=tablebox.winfo_children()[-1].set)
        self.polltree.bind('<Double-1>',self.edit_task)
        for name,color in [('尚未通信',C['muted']),('执行成功',C['success']),('响应超时',C['warning']),('地址不匹配',C['error']),('功能码错误',C['error']),('帧格式错误',C['error']),('串口错误',C['error']),('CRC错误',C['error']),('Modbus异常响应',C['warning']),('已断开',C['muted'])]:self.polltree.tag_configure(name,foreground=color)
        result=self.panel(p,'▱  解析结果（当前数据）'); result.pack(fill='both',expand=True,pady=(8,0))
        cards=ttk.Frame(result); cards.pack(fill='x',pady=(0,8)); self.cardvars=[]; self.execution_label=None
        for i,label in enumerate(('从机地址','功能码','起始地址（零基）','寄存器数量','轮询周期','最近通信结果')):
            cards.columnconfigure(i,weight=1,uniform='cards'); box=tk.Frame(cards,bg='#FFF0F6',highlightbackground=C['border'],highlightthickness=1); box.grid(row=0,column=i,sticky='nsew',padx=(0,8 if i<5 else 0)); tk.Label(box,text=label,bg='#FFF0F6',fg=C['muted'],font=('Microsoft YaHei UI',9)).pack(anchor='w',padx=12,pady=(6,0)); var=tk.StringVar(value='尚未通信' if i==5 else '—'); self.cardvars.append(var); lab=tk.Label(box,textvariable=var,bg='#FFF0F6',fg=C['muted'] if i==5 else C['primary'],font=('Segoe UI',17,'bold')); lab.pack(anchor='w',padx=12,pady=(0,6))
            if i==5:self.execution_label=lab
        controls=ttk.Frame(result); controls.pack(fill='x',pady=(0,5)); self.kind=tk.StringVar(value='INT16'); self.order=tk.StringVar(value='ABCD'); self.scale=tk.StringVar(value='0.1'); self.unit=tk.StringVar(); self.decimals=tk.StringVar(value='1')
        for var,choices in ((self.kind,['HEX','UINT16','INT16','二进制','UINT32','INT32','FLOAT32']),(self.order,['ABCD','BADC','CDAB','DCBA'])): ttk.Combobox(controls,textvariable=var,values=choices,width=10,state='readonly').pack(side='left',padx=(0,10))
        for label,var in (('倍率',self.scale),('单位',self.unit)): ttk.Label(controls,text=label).pack(side='left',padx=5); ttk.Entry(controls,textvariable=var,width=7).pack(side='left')
        ttk.Label(controls,text='小数位数').pack(side='left',padx=5)
        self.decimal_choice=tk.StringVar(value='1位'); self.decimal_box=ttk.Combobox(controls,textvariable=self.decimal_choice,values=[f'{i}位' for i in range(9)],state='readonly',width=5); self.decimal_box.pack(side='left')
        self.decimal_choice.trace_add('write',self.change_decimals)
        resultbox=ttk.Frame(result);resultbox.pack(fill='both',expand=True)
        self.results=self.tree(resultbox,('从机','零基地址','显示编号','HEX','UINT16','INT16','解析结果','数据状态'),3); self.results.pack(side='left',fill='both',expand=True)
        resultbar=ttk.Scrollbar(resultbox,orient='vertical',command=self.results.yview);resultbar.pack(side='right',fill='y');self.results.configure(yscrollcommand=resultbar.set)
        self.temperature=tk.StringVar(value='—'); self.humidity=tk.StringVar(value='—'); self.latency=tk.StringVar(value='—'); self.crc_status=tk.StringVar(value='等待接收'); self.sample_source=tk.StringVar(value='普通 Modbus · 未启用 EID041 预设'); self.stats=tk.StringVar(value='尚未通信')
        statebar=ttk.Frame(result);statebar.pack(fill='x',pady=4)
        self.run_status=tk.StringVar(value='未连接');self.transaction_status=tk.StringVar(value='无在途事务')
        ttk.Label(statebar,text='运行状态：').pack(side='left');ttk.Label(statebar,textvariable=self.run_status).pack(side='left',padx=(0,20))
        ttk.Label(statebar,text='当前事务：').pack(side='left');ttk.Label(statebar,textvariable=self.transaction_status).pack(side='left')
        meta=ttk.Frame(result); meta.pack(fill='x',pady=(5,0))
        for label,var in (('',self.sample_source),('  响应 ',self.latency),('  CRC ',self.crc_status)): ttk.Label(meta,text=label).pack(side='left'); ttk.Label(meta,textvariable=var,style='Muted.TLabel').pack(side='left')
        ttk.Label(result,textvariable=self.stats,style='Muted.TLabel').pack(anchor='w')
    def connect(self):
        if self.tabs.index('current')==4:
            if self.transport:self.stop_monitor()
            else:self.start_monitor()
            return
        if self.pending or self.resetting:return
        if not self.transport and self.tabs.index('current')==1:
            if not messagebox.askyesno('启用虚拟从站服务','请确认总线上没有相同地址的真实从机，避免响应冲突。是否启用从站服务？'):return
            self.stop_polling()
        if self.transport:
            self.stop_polling(); self.closing_connection=True
        self.pending=True; self.connect_button.state(['disabled'])
        super().connect()
    def connection_display(self,data):
        if self.transport and getattr(self,'mode',0)==2:
            self.closing_connection=False;self.pending=False
            self.connect_button.state(['!disabled'])
            self.status.set('Monitor???? ? ???? ? ????0??')
            self.active_port.set(self.port.get());self.mode_text.set('Monitor')
            self.device_description.set('??????????????')
            for widget in self.config_widgets:widget.state(['disabled'])
            return
        self.closing_connection=False
        if not self.transport:
            self.mark_disconnected(preserve_serial_error='设备拔出' in str(data))
            if '设备拔出' in str(data):self.cardvars[-1].set('串口错误');self.execution_label.configure(fg=C['error'])
        else:
            for task in self.task_model.tasks.values():task.status='尚未通信'
            self.refresh_tasks()
        self.pending=False; self.connect_button.state(['!disabled'])
        opened=self.transport
        if isinstance(data,tuple) and opened:
            simulated=isinstance(opened,MemoryTransport); mode='从站' if self.mode==1 else '主站'
            port='' if simulated else opened.serial.port
            self.status.set('● '+('内存模拟' if simulated else '真实串口 · '+port)+' · '+mode)
            self.active_port.set('已连接'); ttk.Style(self).configure('Status.TLabel',foreground=C['success']); self.mode_text.set(''); self.device_description.set('非真实硬件' if simulated else next((d for d,p in self.portmap.items() if p==port),'串口设备'))
        else: self.status.set('● 已断开'); self.active_port.set(''); self.device_description.set('未连接设备'); ttk.Style(self).configure('Status.TLabel',foreground=C['muted'])
        for widget in self.config_widgets: widget.state(['disabled'] if opened else ['!disabled'])
        if not opened:
            for widget in self.config_widgets:
                if isinstance(widget,ttk.Combobox):widget.state(['readonly'])
        self.update_service()
        self.run_status.set('已停止' if opened else '未连接')
    def enqueue(self,req,a,task_id=None):
        if self.resetting or self.closing_connection or getattr(self,'role_blocked',False):return
        if getattr(self,'mode',0)==2:raise ValueError('Monitor只读模式不允许发送请求')
        digits=int(self.decimals.get())
        if not 0<=digits<=8:raise ValueError('小数位应为 0..8')
        self.jobs.put(('request',(req,a,float(self.timeout.get())/1000,int(self.retry.get()),self.kind.get(),self.order.get(),float(self.scale.get()),self.unit.get(),task_id)))
    def stop_polling(self):
        self.poll=False
        if hasattr(self,'run_status'):self.run_status.set('已停止' if self.transport else '未连接')
        if self.poll_timer is not None:self.after_cancel(self.poll_timer);self.poll_timer=None
    def mark_disconnected(self,preserve_serial_error=False):
        self.stop_polling();self.inflight=False
        for task in self.task_model.tasks.values():
            if not (preserve_serial_error and task.status=='串口错误'):task.status='已断开'
        self.history_keys.update(self.latest.items)
        self.refresh_tasks();self.redraw_results()
        self.cardvars[-1].set('已断开');self.execution_label.configure(fg=C['muted'])
        self.latency.set('—');self.crc_status.set('等待接收')
    def reset_dialog(self):
        if self.resetting:return
        dialog=tk.Toplevel(self);dialog.title('重置软件数据');dialog.transient(self);dialog.grab_set()
        ttk.Label(dialog,text='仅清理本软件的数据，不会向设备发送任何指令。',padding=12).pack(anchor='w')
        choices={}
        for key,label in [('results','清除寄存器解析结果'),('counts','清除通信成功及失败次数'),('timing','清除响应耗时统计'),('states','清除从机通信状态'),('logs','清除通信报文日志'),('tasks','清除多从机轮询任务')]:
            var=tk.BooleanVar(value=key!='tasks');choices[key]=var;ttk.Checkbutton(dialog,text=label,variable=var).pack(anchor='w',padx=16,pady=5)
        actions=ttk.Frame(dialog);actions.pack(fill='x',padx=12,pady=12)
        def confirm():
            options={key:var.get() for key,var in choices.items()};dialog.destroy();self.begin_reset(options)
        ttk.Button(actions,text='取消',command=dialog.destroy).pack(side='right',padx=5)
        ttk.Button(actions,text='确认重置',style='Primary.TButton',command=confirm).pack(side='right')
    def begin_reset(self,options):
        if self.resetting:return
        self.stop_polling();self.resetting=True
        self.cardvars[-1].set('等待事务结束');self.execution_label.configure(fg=C['warning'])
        self.connect_button.state(['disabled'])
        # 单一通信工作线程按 FIFO 处理：所有已排队请求的结果先于 reset_done。
        self.jobs.put(('reset_data',dict(options)))
    def finish_reset(self,options):
        if self.controller:
            if options.get('counts'):
                for key in ('尝试','发送','事务','成功','失败','超时','CRC错误','异常'):self.controller.stats.pop(key,None)
            if options.get('timing'):
                self.controller.times.clear()
                for key in ('耗时样本','耗时合计','最小耗时','最大耗时'):self.controller.stats.pop(key,None)
        if options.get('results'):self.latest.items.clear();self.history_keys.clear()
        if options.get('tasks'):self.task_model.tasks.clear()
        for task in self.task_model.tasks.values():
            task.due=0
            if options.get('counts'):task.success=0;task.failure=0
            if options.get('timing'):task.latency=None
            if options.get('states'):task.status='尚未通信'
        if options.get('logs'):self.clear()
        if options.get('timing'):self.latency.set('—');self.cycle_ms=0
        if options.get('states'):self.crc_status.set('等待接收')
        self.inflight=False;self.refresh_tasks();self.redraw_results()
        if options.get('tasks'):
            for var in self.cardvars[:-1]:var.set('—')
        self.cardvars[-1].set('尚未通信');self.execution_label.configure(fg=C['muted'])
        self.sample_source.set('软件数据已重置，自动轮询已停止')
        counts=dict(self.controller.stats) if self.controller else {}
        times=self.controller.times if self.controller else []
        timing=f'{times[-1]:.1f} / {sum(times)/len(times):.1f} / {max(times):.1f} ms' if times else '— / — / —'
        self.stats.set(f'成功 {counts.get("成功",0)} · 失败 {sum(counts.get(k,0) for k in ("超时","异常"))} · 最近 / 平均 / 最大耗时 {timing}')
        self.resetting=False;self.connect_button.state(['!disabled']);self.transaction_status.set('无在途事务');self.refresh_statistics()
    def operation_display(self,data):
        req,a,task_id=data; task=self.task_model.tasks.get(task_id)
        period=task.config[4] if task else self.period.get()
        for var,value in zip(self.cardvars,(req[0],f'{req[1]:02X}',a,int.from_bytes(req[4:6],'big') if req[1] in (1,2,3,4,15,16) else 1,str(period)+' ms')):var.set(value)
        self.transaction_status.set(f'从机 {req[0]} · 正在发送')
    def refresh_tasks(self):
        selected=self.polltree.selection(); self.polltree.delete(*self.polltree.get_children())
        self.rows=[t.config for t in self.task_model.tasks.values()]
        for t in self.task_model.tasks.values():
            self.polltree.insert('','end',iid=str(t.id),values=(*t.config,'—' if t.latency is None else f'{t.latency:.1f}',t.success,t.failure,t.status),tags=(t.status,))
        for id in selected:
            if self.polltree.exists(id):self.polltree.selection_add(id)
        self.polltree.configure(height=max(1,min(5,len(self.rows))))
        if self.rows:self.empty_label.pack_forget()
        elif not self.empty_label.winfo_manager():self.empty_label.pack(anchor='w',before=self.task_tablebox)
        self.task_count.set(f'多从机轮询管理 · {len(self.rows)} 个任务'); self.empty_hint.set('' if self.rows else '暂无轮询任务，请添加任务或直接开始轮询。')
    def add_row(self):
        try:self.task_model.add((*self.params(),int(self.period.get()))); self.refresh_tasks()
        except Exception as e:messagebox.showerror('轮询任务',str(e))
    def remove_row(self):
        for id in self.polltree.selection():self.task_model.remove(int(id))
        self.refresh_tasks()
    def edit_task(self,event=None):
        selected=self.polltree.selection()
        if not selected:return
        id=int(selected[0]); task=self.task_model.tasks[id]; dialog=tk.Toplevel(self); dialog.title('修改轮询任务'); dialog.transient(self); dialog.grab_set()
        variables=[]
        for row,(label,value) in enumerate(zip(('从机地址','读取功能码','零基地址','数量','周期 ms'),task.config)):variables.append(self.field(dialog,label,str(value),row,0))
        def save():
            try:self.task_model.edit(id,tuple(parse_int(v.get()) for v in variables)); self.refresh_tasks(); dialog.destroy()
            except Exception as e:messagebox.showerror('轮询任务',str(e),parent=dialog)
        ttk.Button(dialog,text='保存',command=save).grid(row=5,column=1,pady=10)
    def start_poll(self):
        try:
            if self.poll or self.resetting or self.closing_connection:return
            if not self.transport or self.mode!=0 or getattr(self,'role_blocked',False):raise ValueError('请先连接主站串口或内存模拟')
            if self.poll_timer is not None:self.after_cancel(self.poll_timer); self.poll_timer=None
            if not self.task_model.tasks:self.task_model.add((*self.params(),int(self.period.get()))); self.refresh_tasks()
            for t in self.task_model.tasks.values():t.due=0
            self.cycle_expected=set(self.task_model.tasks);self.cycle_done=set();self.cycle_started=None
            self.run_status.set('轮询中');self.poll=True; self.tick()
        except Exception as e:messagebox.showerror('轮询任务',str(e))
    def tick(self):
        import time
        self.poll_timer=None
        if not self.poll or self.resetting or self.closing_connection or not self.transport:return
        if not self.inflight and self.jobs.empty():
            task=self.task_model.next_due(time.monotonic())
            if task:
                from core.modbus_rtu import request
                if self.cycle_started is None:
                    import time
                    self.cycle_started=time.monotonic()
                self.inflight=True; self.enqueue(request(*task.config[:4]),task.config[2],task.id)
        self.poll_timer=self.after(20,self.tick)
    def task_outcome(self,data):
        task_id,req,ok,ms,reason=data
        if task_id is not None:
            self.inflight=False
            task=self.task_model.tasks.get(task_id)
            if task and task.config[:4]==(req[0],req[1],int.from_bytes(req[2:4],'big'),int.from_bytes(req[4:6],'big')):self.task_model.outcome(task_id,ok,ms,reason)
            self.refresh_tasks()
        if not ok:self.latest.fail(req); self.history_keys.add(self.latest.key(req));self.redraw_results()
        self.cardvars[-1].set('执行成功' if ok else reason)
        self.execution_label.configure(fg=C['success'] if ok else C['warning'] if reason in ('响应超时','Modbus异常响应') else C['error'])
        self.transaction_status.set('无在途事务');self.refresh_statistics()
        if task_id is not None and getattr(self,'cycle_started',None) is not None:
            import time
            self.cycle_done.add(task_id)
            if self.cycle_expected.intersection(self.task_model.tasks).issubset(self.cycle_done):
                self.cycle_ms=(time.monotonic()-self.cycle_started)*1000;self.cycle_started=None;self.cycle_expected=set(self.task_model.tasks);self.cycle_done.clear();self.refresh_statistics()
    def change_decimals(self,*args):
        self.decimals.set(self.decimal_choice.get().replace('位','')); self.redraw_results()
    def on_ui_error(self,text):
        self.pending=False;self.connect_button.state(['!disabled']);self.transaction_status.set('无在途事务')
        self.refresh_statistics()
    def progress_display(self,data):
        state,sid,attempt=data
        self.transaction_status.set(f'从机 {sid} · {state}'+(f'（重试 {attempt}）' if attempt else ''))
    def diagnostic_display(self,data):
        from datetime import datetime
        result,frame,detail,ms=data
        row=(datetime.now().isoformat(sep=' ',timespec='milliseconds'),result,frame.hex(' ').upper() if frame else '—',len(frame),'—',f'{ms:.1f}' if ms else '—',detail)
        self.records.append(row);self.records=self.records[-20000:]
        if not self.paused:
            self.monitor.insert('','end',values=row,tags=('TX' if result=='执行成功' else 'timeout' if result in ('响应超时','重试','事务结束') else 'bad',))
            if len(self.monitor.get_children())>500:self.monitor.delete(self.monitor.get_children()[0])
            self.monitor.yview_moveto(1)
        self.refresh_statistics()
    def refresh_statistics(self):
        s=self.controller.stats if self.controller else {}
        ts=self.controller.times if self.controller else []
        timing=f'{ts[-1]:.1f} / {s.get("耗时合计",0)/s.get("耗时样本",1):.1f} / {s.get("最小耗时",0):.1f} / {s.get("最大耗时",0):.1f} ms' if ts else '— / — / — / —'
        cycle=f'{self.cycle_ms:.1f} ms' if getattr(self,'cycle_ms',0) else '—'
        self.stats.set(f'请求尝试 {s.get("尝试",0)} · TX发送 {s.get("发送",0)} · 成功事务 {s.get("成功",0)} · 失败事务 {s.get("失败",0)} · 超时 {s.get("超时",0)} · CRC错误 {s.get("CRC错误",0)} · 异常响应 {s.get("异常",0)}\n最近 / 平均 / 最小 / 最大响应耗时 {timing} · 完整轮询实际耗时 {cycle}')
    def format_value(self,value,unit=''):
        try: digits=max(0,min(8,int(self.decimals.get())))
        except ValueError: digits=1
        return (f'{value:.{digits}f}' if isinstance(value,(int,float)) else str(value))+(' '+unit if unit else '')
    def render_result(self,data):
        if data[0][1] in (1,2,3,4):self.latest.store(data,self.preset_enabled);self.history_keys.discard(self.latest.key(data[0]))
        self.redraw_results(); self.cardvars[-1].set('执行成功'); self.execution_label.configure(fg=C['success'])
    def redraw_results(self):
        if not hasattr(self,'results'):return
        self.results.delete(*self.results.get_children()); self.results.tag_configure('stale',foreground=C['warning']);self.results.tag_configure('history',foreground=C['muted'])
        for data,preset,stale in self.latest.items.values():self.draw_result(data,preset,stale)
        self.results.configure(height=max(1,min(3,len(self.results.get_children()))))
    def draw_result(self,data,preset,stale):
        req,a,vals,k,o,s,u=data; parsed=decode(vals,k,o,s); pair=k in ('UINT32','INT32','FLOAT32')
        for i,v in enumerate(vals):
            address=a+i; sensor=preset and req[1] in (3,4) and address in (0,1) and not pair
            if sensor: text=self.format_value((v-65536 if address==0 and v>=32768 else v)*.1,'℃' if address==0 else '%RH')
            elif isinstance(parsed,list):
                ix=i//2 if pair else i; text=self.format_value(parsed[ix],u) if (not pair or i%2==0) and ix<len(parsed) else '—'
            else: text=str(parsed) if i==0 else '—'
            self.results.insert('','end',values=(req[0],f'0x{address:04X}',(30001 if req[1]==4 else 40001)+address if req[1] in (3,4) else '位地址',f'{v:04X}',v,v-65536 if v>=32768 else v,text,'历史数据' if self.latest.key(req) in self.history_keys else '历史数据' if stale else '有效'),tags=('history' if self.latest.key(req) in self.history_keys else 'stale' if stale else 'even',))
    def preset(self):
        self.preset_enabled=True; self.sample_source.set('EID041 温湿度预设已启用'); super().preset()
    def detail(self,event=None):
        items=self.monitor.selection()
        if items:
            row=self.monitor.item(items[0],'values'); dialog=tk.Toplevel(self); dialog.title('完整报文详情'); text=tk.Text(dialog,width=100,height=12,font=('Consolas',11),wrap='word'); text.pack(fill='both',expand=True,padx=12,pady=12); text.insert('1.0','\n'.join(map(str,row)))
