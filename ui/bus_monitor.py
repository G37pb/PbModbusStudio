"""Monitor presentation: Chinese labels, transaction-first responsive layout."""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
from core.numbers import parse_int
from core.bus_monitor import select_records
from .scrolling import Tooltip
from .theme import COLORS as C
from .monitor_text import DIRECTIONS, STATUSES, CRC_STATES, enum_label, enum_value, reason_text, export_chinese, latency_text

class BusMonitorUI:
    def monitor_button(self,*args,**kwargs):
        kwargs.setdefault('style','Bus.TButton')
        if kwargs['style']=='Primary.TButton':kwargs['style']='BusPrimary.TButton'
        return ttk.Button(*args,**kwargs)

    def monitor_table(self,parent,columns,height):
        box=ttk.Frame(parent);box.pack(fill='both',expand=True)
        if not hasattr(self,'bus_table_boxes'):self.bus_table_boxes=[]
        self.bus_table_boxes.append(box)
        table=self.tree(box,columns,height)
        table.configure(style="Bus.Treeview")
        table.grid(row=0,column=0,sticky='nsew');box.rowconfigure(0,weight=1);box.columnconfigure(0,weight=1)
        sy=ttk.Scrollbar(box,orient='vertical',command=table.yview);sy.grid(row=0,column=1,sticky='ns')
        sx=ttk.Scrollbar(box,orient='horizontal',command=table.xview);sx.grid(row=1,column=0,sticky='ew')
        table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        return table

    def monitor_ui(self):
        style=ttk.Style(self);style.configure("Bus.Treeview",rowheight=24,font=("Microsoft YaHei UI",9));style.configure("Bus.Treeview.Heading",font=("Microsoft YaHei UI",9))
        self.bus_engine=None;self.role_blocked=False;self.bus_revision=-1;self.bus_paused=False
        self.bus_records=([],[]);self.bus_raw_visible=False
        p=self.bus_root=ttk.Frame(self.bp,padding=(2,0));p.pack(fill='both',expand=True)
        p.columnconfigure(0,weight=1);p.rowconfigure(5,weight=3);p.rowconfigure(6,weight=2)
        bar=self.bus_operation_bar=ttk.Frame(p);bar.grid(row=0,column=0,sticky='ew',pady=(0,6))
        self.bus_start_button=self.monitor_button(bar,text='▶ 开始监听',style='Primary.TButton',command=self.start_monitor)
        self.bus_start_button.pack(side='left',padx=(0,6))
        self.monitor_button(bar,text='■ 停止监听',command=self.stop_monitor).pack(side='left',padx=(0,12))
        self.monitor_button(bar,text='刷新串口',command=self.refresh).pack(side='left',padx=(0,10))
        self.bus_wait=tk.StringVar(value='100');self.bus_usb=tk.StringVar(value='60')
        ttk.Label(bar,text='观测等待（ms）').pack(side='left');ttk.Entry(bar,textvariable=self.bus_wait,width=6).pack(side='left',padx=(4,12))
        label=ttk.Label(bar,text='USB分段接收容差（ms）');label.pack(side='left')
        field=ttk.Entry(bar,textvariable=self.bus_usb,width=5);field.pack(side='left',padx=4)
        tip='USB和系统调度可能使同一RTU帧分段到达。默认60ms；与RTU字符间隔取较大值处理残缺数据。\n此设置不改变协议长度或CRC校验，也不是硬件级总线时间。'
        self.bus_usb_tooltip=Tooltip(label,tip);Tooltip(field,tip)
        self.bus_state=tk.StringVar(value='未连接 · 被动只读')
        self.bus_state_label=ttk.Label(bar,textvariable=self.bus_state,foreground=C['muted']);self.bus_state_label.pack(side='right',padx=6)
        cards=self.bus_cards=ttk.Frame(p);cards.grid(row=1,column=0,sticky='ew',pady=(0,5))
        self.bus_cardvars={};self.bus_number_labels=[];self.bus_title_labels=[]
        for i,(key,title) in enumerate([('requests','请求帧数量'),('responses','应答帧数量'),('crc','CRC错误数量'),('missing','未观测到应答'),('average','平均观测响应耗时'),('tx','软件主动发送字节数')]):
            cards.columnconfigure(i,weight=1,uniform='monitorcards')
            card=tk.Frame(cards,bg='#FFF0F6',highlightbackground=C['border'],highlightthickness=1)
            card.grid(row=0,column=i,sticky='ew',padx=(0,6 if i<5 else 0))
            title_label=tk.Label(card,text=title,bg='#FFF0F6',fg=C['muted'],font=('Microsoft YaHei UI',9));title_label.pack(anchor='w',padx=10,pady=(5,0));self.bus_title_labels.append(title_label)
            var=tk.StringVar(value='0 字节' if key=='tx' else '—' if key=='average' else '0');self.bus_cardvars[key]=var
            number=tk.Label(card,textvariable=var,bg='#FFF0F6',fg=C['primary'],font=('Segoe UI',21,'bold'));number.pack(anchor='w',padx=10,pady=(0,4));self.bus_number_labels.append(number)
        self.bus_summary=tk.StringVar(value='上位机观测值，非硬件级时序。方向有歧义时不强行判定；未观测到应答不代表主站超时。')
        self.bus_aux=ttk.Label(p,textvariable=self.bus_summary,style='Muted.TLabel',wraplength=1200)
        self.bus_aux_tooltip=Tooltip(self.bus_aux,'')
        self.bus_aux.grid(row=2,column=0,sticky='ew',pady=(0,5))
        filters=self.bus_filter_bar=ttk.Frame(p);filters.grid(row=3,column=0,sticky='ew',pady=(0,6))
        self.bus_filters={};self.bus_filter_widgets={}
        for key,title,mapping,width in [('sid','站号',None,6),('fc','功能码',None,6),('direction','推断方向',DIRECTIONS,12),('status','事务状态',STATUSES,23)]:
            ttk.Label(filters,text=title).pack(side='left',padx=(0,4))
            var=tk.StringVar(value=mapping[''] if mapping else '');self.bus_filters[key]=var
            widget=ttk.Combobox(filters,textvariable=var,values=list(mapping.values()),state='readonly',width=width) if mapping else ttk.Entry(filters,textvariable=var,width=width)
            widget.pack(side='left',padx=(0,12));self.bus_filter_widgets[key]=widget
        self.monitor_button(filters,text='应用筛选',command=self.filter_monitor).pack(side='left',padx=3)
        self.monitor_button(filters,text='重置筛选',command=self.reset_monitor_filters).pack(side='left',padx=3)
        txbox=self.bus_transaction_box=ttk.LabelFrame(p,text='通讯事务 · 点击事务查看请求、应答与寄存器数据',padding=(6,3))
        txbox.grid(row=5,column=0,sticky='nsew',pady=(0,6))
        self.bus_transactions=self.monitor_table(txbox,('站号','功能码','零基地址','数量','事务状态','观测耗时（ms）'),4)
        for col,width in zip(self.bus_transactions['columns'],(75,85,140,85,280,180)):
            self.bus_transactions.column(col,width=width,minwidth=60)
        for tag,bg,fg in [('observed','#EDF8F0','#267443'),('exception','#FDEBEC','#A43045'),('not observed','#FFF2DE','#985C19'),('ambiguous','#F0EAFA','#735195')]:
            self.bus_transactions.tag_configure(tag,background=bg,foreground=fg)
        self.bus_transactions.bind('<<TreeviewSelect>>',self.monitor_detail)
        detail=self.bus_details=ttk.Frame(p);detail.grid(row=6,column=0,sticky='nsew',pady=(0,5))
        detail.columnconfigure(0,weight=1,uniform='details');detail.columnconfigure(1,weight=1,uniform='details');detail.rowconfigure(0,weight=1)
        left=ttk.LabelFrame(detail,text='寄存器数据解析 · 零基地址',padding=(5,3));left.grid(row=0,column=0,sticky='nsew',padx=(0,6))
        self.bus_values=self.monitor_table(left,('零基地址','HEX','UINT16','INT16'),3)
        for col in self.bus_values['columns']:self.bus_values.column(col,width=100,minwidth=65)
        right=ttk.LabelFrame(detail,text='请求 / 应答报文与说明',padding=(5,3));right.grid(row=0,column=1,sticky='nsew')
        self.bus_detail=tk.Text(right,height=5,wrap='word',state='disabled',font=('Microsoft YaHei UI',9),bg='white',fg=C['text'],relief='flat')
        right.rowconfigure(0,weight=1);right.columnconfigure(0,weight=1)
        self.bus_detail.grid(row=0,column=0,sticky='nsew')
        self.bus_detail_scrollbar=ttk.Scrollbar(right,orient='vertical',command=self.bus_detail.yview)
        self.bus_detail_scrollbar.grid(row=0,column=1,sticky='ns')
        self.bus_detail.configure(yscrollcommand=self.bus_detail_scrollbar.set)
        logs=self.bus_log_section=ttk.Frame(p);logs.grid(row=7,column=0,sticky='ew')
        toolbar=self.panel(p,'▥  通信报文日志')
        # Keep the shared log border and spacing without a duplicate section heading.
        toolbar.winfo_children()[0].pack_forget()
        self.bus_log_toolbar=toolbar.master
        self.bus_log_toolbar.grid(row=4,column=0,sticky='ew',pady=(0,6))
        actions=self.bus_log_actions=ttk.Frame(toolbar);actions.pack(fill='x',pady=(0,6))
        self.bus_raw_toggle=ttk.Button(actions,text='▶ 原始帧记录（展开）',command=self.toggle_monitor_raw);self.bus_raw_toggle.pack(side='left',padx=(0,8))
        self.bus_pause_button=ttk.Button(actions,text='Ⅱ 暂停显示',command=self.pause_monitor);self.bus_pause_button.pack(side='left',padx=(0,8))
        for text,cmd in [('▤ 清空记录',self.clear_monitor),('▣ 复制所选帧',self.copy_monitor),('⇥ 导出 TXT',lambda:self.export_monitor(False)),('⇥ 导出 CSV',lambda:self.export_monitor(True))]:
            ttk.Button(actions,text=text,command=cmd).pack(side='left',padx=(0,8))
        self.bus_raw_body=ttk.Frame(logs)
        self.bus_frames=self.monitor_table(self.bus_raw_body,('上位机时间','推断方向','完整HEX','长度','CRC','原因'),3)
        for col,width in zip(self.bus_frames['columns'],(180,100,480,65,95,340)):self.bus_frames.column(col,width=width,minwidth=55)
        self.bus_frames.bind('<<TreeviewSelect>>',self.monitor_raw_detail)
        p.bind('<Configure>',self.monitor_resize,add='+')
        self.after(100,self.refresh_monitor)

    def monitor_resize(self,event=None):
        # The viewport owns the height. Only weighted table/detail rows absorb pressure.
        width=self.bus_root.winfo_width();height=self.bus_root.winfo_height()
        if width<10 or height<10:return
        self.bus_aux.configure(wraplength=max(350,width-20))
        scale=max(.75,float(self.tk.call('tk','scaling'))/(96/72))
        # Use the stable client height: hiding a shared heading changes the viewport
        # and must not flip the compact mode back and forth.
        compact=self.winfo_height()<900*scale
        tight=self.winfo_height()<760*scale
        self.bus_tight=tight
        style=ttk.Style(self)
        style.configure('Bus.TButton',font=('Microsoft YaHei UI',9 if tight else 10),padding=(6,3) if tight else (10,6))
        style.configure('BusPrimary.TButton',font=('Microsoft YaHei UI',9 if tight else 10),padding=(6,3) if tight else (10,6),background=C['primary'],foreground='white')
        style.map('BusPrimary.TButton',background=[('active',C['hover']),('pressed',C['pressed'])])
        for label in self.bus_title_labels:label.configure(font=('Microsoft YaHei UI',8 if tight else 9))
        for label in self.bus_number_labels:label.configure(font=('Segoe UI',16 if tight else 21,'bold'))
        if tight:
            self.bus_aux.grid_remove()
            if hasattr(self,'serial_heading') and self.tabs.index('current')==4:self.serial_heading.pack_forget()
        else:
            self.bus_aux.grid()
            if hasattr(self,'serial_heading') and self.tabs.index('current')==4 and not self.serial_heading.winfo_manager():self.serial_heading.pack(anchor='w',pady=(0,5),before=self.serial_heading.master.winfo_children()[1])
        for row in (0,1,3):self.bus_root.grid_slaves(row=row,column=0)[0].grid_configure(pady=(0,3 if tight else 6))
        rowheight=max(22,round(20*scale))
        ttk.Style(self).configure('Bus.Treeview',rowheight=rowheight)
        targets=((self.bus_transactions,2 if compact else 7),(self.bus_values,1 if compact else 3),(self.bus_frames,1 if compact else 3))
        for widget,rows in targets:
            if int(widget.cget('height'))!=rows:widget.configure(height=rows)
        textrows=2 if compact else 5
        if int(self.bus_detail.cget('height'))!=textrows:self.bus_detail.configure(height=textrows)
        # The log toolbar is fixed above the tables; table contents scroll independently.
        self.bus_root.rowconfigure(5,weight=3,minsize=0)
        self.bus_root.rowconfigure(6,weight=2,minsize=0)

    def toggle_monitor_raw(self):
        self.bus_raw_visible=not self.bus_raw_visible
        if self.bus_raw_visible:self.bus_raw_body.pack(fill='both',expand=True,pady=(5,0))
        else:self.bus_raw_body.pack_forget()
        self.bus_raw_toggle.configure(text='▼ 原始帧记录（折叠）' if self.bus_raw_visible else '▶ 原始帧记录（展开）')

    def reset_monitor_filters(self):
        for key,var in self.bus_filters.items():var.set(DIRECTIONS[''] if key=='direction' else STATUSES[''] if key=='status' else '')
        self.bus_revision=-1

    def start_monitor(self):
        if self.pending or self.resetting:return
        if self.transport:
            messagebox.showinfo('监听连接','请先停止当前连接，等待断开完成后再开始监听。');return
        try:
            wait=float(self.bus_wait.get())/1000
            if not .001<=wait<=60:raise ValueError('观测等待范围为1～60000ms')
            if self.port.get().startswith('内存'):raise ValueError('请选择串口；离线验收使用注入的合成数据，不连接真实串口。')
            tolerance=float(self.bus_usb.get())/1000
            if not 0<=tolerance<=1:raise ValueError('USB分段接收容差范围为0～1000ms')
            settings=(self.port.get(),parse_int(self.baud.get()),parse_int(self.bits.get()),self.parity.get().upper(),float(self.stops.get()),2,wait,tolerance)
        except ValueError as exc:messagebox.showerror('监听参数',reason_text(str(exc)));return
        self.desired_monitor=True;self.monitor_stop_requested=False
        self.stop_polling();self.role_blocked=True;self.pending=True
        self.connect_button.state(['disabled']);self.jobs.put(('connect',settings))

    def stop_monitor(self):
        self.stop_polling();self.role_blocked=True;self.monitor_stop_requested=True
        self.pending=True;self.connect_button.state(['disabled']);self.jobs.put(('disconnect',None))

    def filter_monitor(self):
        try:
            self.filtered_monitor();self.bus_revision=-1
        except ValueError as exc:messagebox.showerror('监听筛选',reason_text(str(exc)))

    def filtered_monitor(self):
        frames,transactions=self.bus_records
        args={k:(str(parse_int(v.get())) if v.get() else '') for k,v in self.bus_filters.items() if k in ('sid','fc')}
        args['direction']=enum_value(DIRECTIONS,self.bus_filters['direction'].get())
        args['status']=enum_value(STATUSES,self.bus_filters['status'].get())
        tx=select_records(transactions,**args);raw=select_records(frames,**{**args,'status':''})
        if args['status']:
            ids={t['id'] for t in tx};raw=[f for f in raw if f['transaction'] in ids]
        return raw,tx

    def refresh_monitor(self):
        engine=self.bus_engine
        if engine:
            revision,frames,transactions,stats,times=engine.snapshot()
            active=self.transport is not None and getattr(self,'mode',0)==2
            self.bus_state.set(('被动监听中' if active else '已停止监听')+' · 只读'+(' · 显示已暂停' if self.bus_paused else ''))
            self.bus_state_label.configure(foreground=C['success'] if active else C['muted'])
            for key,value in {'requests':str(stats.get('requests',0)),'responses':str(stats.get('response_frames',0)),'crc':str(stats.get('crc_errors',0)),'missing':str(stats.get('not_observed',0)),'average':latency_text(times['average'],stats.get('responses',0)>0,compact=True)+(' ms' if times['average'] is not None else ''),'tx':'0 字节'}.items():self.bus_cardvars[key].set(value)
            fmt=lambda k:latency_text(times[k],stats.get('responses',0)>0)
            self.bus_summary.set(f"异常 {stats.get('exceptions',0)}  ·  方向歧义 {stats.get('ambiguous',0)}  ·  孤立应答 {stats.get('orphans',0)}  ·  淘汰帧 {stats.get('evicted_frames',0)}  ·  跟踪超限 {stats.get('tracking_dropped',0)}  ·  无法准确测量 {stats.get('unmeasurable_timing',0)}  ·  最近 / 最小 / 最大耗时 {fmt('last')} / {fmt('minimum')} / {fmt('maximum')} ms\n请求数含候选请求；应答卡片不含方向歧义候选。时间为上位机观测值；未观测到应答不代表真实主站超时。")
            self.bus_aux_tooltip.text=self.bus_summary.get()
            self.bus_usb_tooltip.text=self.bus_usb_tooltip.text.split('\n\n')[0]+'\n\n'+self.bus_summary.get()
            if not self.bus_paused and revision!=self.bus_revision:
                self.bus_records=(frames,transactions)
                try:raw,tx=self.filtered_monitor()
                except ValueError:raw,tx=[],[]
                selected=self.bus_transactions.selection()
                self.bus_frames.delete(*self.bus_frames.get_children())
                for f in raw[-250:]:self.bus_frames.insert('','end',iid=str(f['id']),values=(datetime.fromtimestamp(f['wall']).isoformat(timespec='milliseconds'),enum_label(DIRECTIONS,f['kind']),f['raw'].hex(' ').upper(),len(f['raw']),enum_label(CRC_STATES,f['crc_state']),reason_text(f['reason'])))
                self.bus_transactions.delete(*self.bus_transactions.get_children())
                for t in tx[-250:]:
                    tag='ambiguous' if 'ambiguous' in t['status'] else t['status']
                    self.bus_transactions.insert('','end',iid=str(t['id']),values=(t['sid'],f"{t['fc']:02X}",t['address'],t['quantity'],enum_label(STATUSES,t['status']),latency_text(t['latency_ms'],t['response'] is not None)),tags=(tag,))
                for item in selected:
                    if self.bus_transactions.exists(item):self.bus_transactions.selection_add(item)
                self.bus_revision=revision
        self.after(100,self.refresh_monitor)

    def show_monitor_text(self,text):
        self.bus_detail.configure(state='normal');self.bus_detail.delete('1.0','end');self.bus_detail.insert('1.0',text);self.bus_detail.configure(state='disabled')

    def monitor_raw_detail(self,event=None):
        ids=self.bus_frames.selection()
        if not ids:return
        f=next((f for f in self.bus_records[0] if str(f['id'])==ids[0]),None)
        if f:self.show_monitor_text(f['raw'].hex(' ').upper()+'\n'+enum_label(DIRECTIONS,f['kind'])+' / CRC '+enum_label(CRC_STATES,f['crc_state'])+'\n'+reason_text(f['reason']))

    def monitor_detail(self,event=None):
        ids=self.bus_transactions.selection()
        if not ids:return
        t=next((t for t in self.bus_records[1] if str(t['id'])==ids[0]),None)
        if not t:return
        req=t['request']['raw'].hex(' ').upper();res=t['response']['raw'].hex(' ').upper() if t['response'] else '未捕获'
        self.show_monitor_text(f"请求帧：{req}\n应答帧：{res}\n事务状态：{enum_label(STATUSES,t['status'])}\n说明：{reason_text(t['note'])}")
        self.bus_values.delete(*self.bus_values.get_children())
        for i,v in enumerate(t['values']):self.bus_values.insert('','end',values=(t['address']+i,f'{v:04X}',v,v-65536 if v>=32768 else v))

    def pause_monitor(self):
        self.bus_paused=not self.bus_paused;self.bus_revision=-1
        self.bus_pause_button.configure(text='Ⅱ 恢复显示' if self.bus_paused else 'Ⅱ 暂停显示')

    def clear_monitor(self):
        if self.bus_engine:self.bus_engine.clear()
        self.bus_revision=-1;self.show_monitor_text('');self.bus_values.delete(*self.bus_values.get_children())

    def copy_monitor(self):self.copy_text('\n'.join(self.bus_frames.item(i,'values')[2] for i in self.bus_frames.selection()))

    def export_monitor(self,csv_mode):
        if self.bus_engine:
            _,frames,tx,_,_=self.bus_engine.snapshot();self.bus_records=(frames,tx)
        try:raw,tx=self.filtered_monitor()
        except ValueError as exc:messagebox.showerror('监听筛选',reason_text(str(exc)));return
        path=filedialog.asksaveasfilename(defaultextension='.csv' if csv_mode else '.txt')
        if path:
            with open(path,'w',encoding='utf-8-sig',newline='') as f:f.write(export_chinese(raw,tx,csv_mode))
