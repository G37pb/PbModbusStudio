from core.numbers import parse_int
import tkinter as tk
from tkinter import ttk,messagebox
from datetime import datetime
from core.slave import Device
from core.address_space import SparseData, page_bounds
from core.crc16 import crc16,seal,valid
from .theme import COLORS as C
from .frame_analysis import hex_bytes,analyze_frame

AREAS={'线圈':'coils','离散输入':'discrete','保持寄存器':'holding','输入寄存器':'inputs'}
class ToolsPages:
    def slave_ui(self):
        self.bank.devices.clear();self.slave_metrics={};self.selected_slave=None
        p=self.panel(self.sp,'虚拟从机管理');p.pack(fill='x')
        ttk.Label(p,text='本页面用于模拟Modbus从机，不代表实际连接的物理设备。').pack(anchor='w')
        self.service_status=tk.StringVar(value='从站串口服务：未运行 · 尚未收到请求')
        ttk.Label(p,textvariable=self.service_status,style='Muted.TLabel').pack(anchor='w',pady=5)
        bar=ttk.Frame(p);bar.pack(fill='x');self.ds=self.field(bar,'虚拟从机 ID','1',0,0)
        for col,(label,fn) in enumerate([('添加虚拟从机',self.add_device),('删除选中从机',self.delete_devices),('清空虚拟从机',self.clear_devices)]):ttk.Button(bar,text=label,command=fn).grid(row=0,column=col+2,padx=5)
        self.device_count=tk.StringVar(value='虚拟从机：0 个');ttk.Label(p,textvariable=self.device_count).pack(anchor='w',pady=5)
        self.device_empty=tk.StringVar(value='暂无虚拟从机，请添加设备');ttk.Label(p,textvariable=self.device_empty,style='Muted.TLabel').pack(anchor='w')
        self.devtable=self.tree(p,('ID','配置状态','故障注入','故障模式','请求接收次数','响应次数','异常次数','最近请求时间'),3);self.devtable.pack(fill='x')
        self.devtable.bind('<<TreeviewSelect>>',self.select_device);self.devtable.bind('<Double-1>',self.select_device)
        edit=self.panel(self.sp,'当前虚拟从机 · 数据与响应配置');edit.pack(fill='x',pady=(8,0))
        self.selected_label=tk.StringVar(value='请先添加或选择虚拟从机');ttk.Label(edit,textvariable=self.selected_label).pack(anchor='w')
        config=ttk.Frame(edit);config.pack(fill='x',pady=5)
        self.online=tk.BooleanVar(value=True);self.enabled=tk.BooleanVar(value=False)
        ttk.Checkbutton(config,text='允许响应',variable=self.online).pack(side='left',padx=6);ttk.Checkbutton(config,text='启用故障注入',variable=self.enabled).pack(side='left',padx=6)
        self.fault=tk.StringVar(value='正常响应');ttk.Combobox(config,textvariable=self.fault,values=['正常响应','完全不响应','延迟响应','CRC 错误','错误功能码','错误从机地址','截断响应帧','Modbus 异常响应','概率丢弃'],state='readonly',width=19).pack(side='left',padx=6)
        f=ttk.Frame(edit);f.pack(fill='x');self.delay=self.field(f,'延迟 ms','500',0,0);self.drop=self.field(f,'丢弃概率 0..1','0.5',0,2);self.exc=self.field(f,'异常码','2',0,4)
        self.table=tk.StringVar(value='保持寄存器');area=ttk.Combobox(f,textvariable=self.table,values=list(AREAS),state='readonly',width=12);area.grid(row=1,column=0,columnspan=2,pady=6);area.bind('<<ComboboxSelected>>',lambda e:self.show_registers())
        self.da=self.field(f,'零基地址','0',1,2);self.dv=self.field(f,'寄存器值','0',1,4)
        ttk.Button(f,text='应用数据 / 状态',command=self.edit_device).grid(row=1,column=6,padx=10)
        ttk.Label(edit,text='四类数据区独立；值支持十进制/0x，寄存器支持 -32768..65535，位数据仅 0/1。点击应用后生效。',style='Muted.TLabel').pack(anchor='w')
        paging=ttk.Frame(edit);paging.pack(fill='x',pady=5)
        self.register_start=self.field(paging,'起始 / 跳转地址','0',0,0)
        ttk.Button(paging,text='跳转',command=self.jump_registers).grid(row=0,column=2,padx=5)
        ttk.Button(paging,text='上一页',command=lambda:self.move_register_page(-1)).grid(row=0,column=3,padx=5)
        ttk.Button(paging,text='下一页',command=lambda:self.move_register_page(1)).grid(row=0,column=4,padx=5)
        ttk.Label(paging,text='每页项数').grid(row=0,column=5,padx=5)
        self.register_page_size=tk.StringVar(value='64');self.register_page_start=0
        sizes=ttk.Combobox(paging,textvariable=self.register_page_size,values=(16,32,64,128,256),state='readonly',width=6)
        sizes.grid(row=0,column=6);sizes.bind('<<ComboboxSelected>>',lambda e:self.jump_registers())
        self.register_range=tk.StringVar();ttk.Label(edit,textvariable=self.register_range,style='Muted.TLabel').pack(anchor='w')
        box=ttk.Frame(edit);box.pack(fill='x',pady=6);self.regtable=self.tree(box,('零基地址','显示编号','HEX','UINT16','INT16','寄存器值'),5);self.regtable.pack(side='left',fill='x',expand=True)
        sb=ttk.Scrollbar(box,orient='vertical',command=self.regtable.yview);sb.pack(side='right',fill='y');self.regtable.configure(yscrollcommand=sb.set);self.regtable.bind('<<TreeviewSelect>>',self.pick_register);self.regtable.bind('<Double-1>',self.pick_register)
        self.show_devices()
    def add_virtual(self,sid):
        if not 1<=sid<=247:raise ValueError('ID 必须为 1..247')
        with self.bank.lock:
            if sid in self.bank.devices:raise ValueError('此虚拟从机 ID 已存在')
            d=Device();d.holding=SparseData();d.inputs=SparseData();self.bank.devices[sid]=d
        self.slave_metrics[sid]=[0,0,0,'—'];self.show_devices();self.devtable.selection_set(str(sid));self.select_device()
    def add_device(self):
        try:self.add_virtual(parse_int(self.ds.get()))
        except Exception as e:messagebox.showerror('虚拟从机',str(e))
    def delete_devices(self):
        ids=[int(i) for i in self.devtable.selection()]
        with self.bank.lock:
            for sid in ids:self.bank.devices.pop(sid,None);self.slave_metrics.pop(sid,None)
        if self.selected_slave in ids:self.selected_slave=None;self.regtable.delete(*self.regtable.get_children());self.selected_label.set('请先添加或选择虚拟从机')
        self.show_devices()
    def clear_devices(self):
        if not messagebox.askyesno('清空虚拟从机','确认清空所有虚拟从机配置及其数据？此操作不改变物理设备。'):return
        with self.bank.lock:self.bank.devices.clear();self.slave_metrics.clear()
        self.selected_slave=None;self.regtable.delete(*self.regtable.get_children());self.selected_label.set('请先添加或选择虚拟从机');self.show_devices()
    def show_devices(self):
        selection=self.devtable.selection();self.devtable.delete(*self.devtable.get_children())
        with self.bank.lock:
            for sid,d in self.bank.devices.items():self.devtable.insert('','end',iid=str(sid),values=(sid,'允许响应' if d.online else '禁止响应','已启用' if d.fault_enabled else '未启用',d.fault,*self.slave_metrics.get(sid,[0,0,0,'—'])))
        for item in selection:
            if self.devtable.exists(item):self.devtable.selection_add(item)
        self.device_count.set(f'虚拟从机：{len(self.bank.devices)} 个');self.device_empty.set('' if self.bank.devices else '暂无虚拟从机，请添加设备')
        self.devtable.configure(height=max(1,min(4,len(self.bank.devices))))
    def select_device(self,event=None):
        ids=self.devtable.selection()
        if not ids:return
        sid=int(ids[0])
        if sid==self.selected_slave and event is not None and str(event.type)!='4':return
        self.selected_slave=sid;self.ds.set(str(sid));self.selected_label.set(f'当前选中：虚拟从机 {sid}（配置不代表已通信）')
        with self.bank.lock:
            d=self.bank.devices.get(sid)
            if not d:return
            self.online.set(d.online);self.enabled.set(d.fault_enabled);self.fault.set(d.fault);self.delay.set(str(d.delay*1000));self.drop.set(str(d.drop));self.exc.set(str(d.exception))
        self.show_registers()
    def jump_registers(self):
        try:
            start,size=parse_int(self.register_start.get()),int(self.register_page_size.get())
            page_bounds(start,size)
            self.register_page_start=start;self.show_registers()
        except ValueError as e:messagebox.showerror('寄存器地址',str(e))
    def move_register_page(self,direction):
        size=int(self.register_page_size.get())
        start=max(0,min(65535,self.register_page_start+direction*size))
        if direction>0 and self.register_page_start+size>=65536:return
        self.register_start.set(str(start));self.jump_registers()
    def show_registers(self):
        self.regtable.delete(*self.regtable.get_children())
        start,stop=page_bounds(self.register_page_start,int(self.register_page_size.get()))
        self.register_range.set(f'零基地址 {start}～{stop-1} / 0～65535；未设置值为 0。显示编号仅作参考，通讯使用零基地址。')
        with self.bank.lock:
            d=self.bank.devices.get(self.selected_slave)
            if not d:return
            name=self.table.get();values=getattr(d,AREAS[name]);base={'线圈':1,'离散输入':10001,'保持寄存器':40001,'输入寄存器':30001}[name]
            for a in range(start,stop):
                v=values[a];self.regtable.insert('','end',iid=str(a),values=(f'{a} / 0x{a:04X}',base+a,f'{v:04X}',v,v-65536 if v>=32768 else v,v))
    def pick_register(self,event=None):
        ids=self.regtable.selection()
        if ids:self.da.set(ids[0]);self.dv.set(str(self.regtable.item(ids[0],'values')[-1]))
    def edit_device(self):
        try:
            sid=self.selected_slave
            if sid is None:raise ValueError('请先选择虚拟从机')
            a=parse_int(self.da.get());v=parse_int(self.dv.get());delay=float(self.delay.get())/1000;drop=float(self.drop.get());exc=int(self.exc.get())
            if not 0<=a<=65535 or not -32768<=v<=65535 or not 0<=delay<=60 or not 0<=drop<=1 or not 1<=exc<=255:raise ValueError('地址须为 0..65535；请检查寄存器值及故障参数范围')
            if self.table.get() in ('线圈','离散输入') and v not in (0,1):raise ValueError('位数据仅允许 0/1')
            with self.bank.lock:
                d=self.bank.devices[sid];getattr(d,AREAS[self.table.get()])[a]=v&65535;d.online=self.online.get();d.fault_enabled=self.enabled.get();d.fault=self.fault.get();d.delay=delay;d.drop=drop;d.exception=exc
            if not self.register_page_start<=a<min(self.register_page_start+int(self.register_page_size.get()),65536):
                self.register_page_start=a;self.register_start.set(str(a))
            self.show_devices();self.show_registers()
        except Exception as e:messagebox.showerror('虚拟从机配置',str(e))
    def slave_activity(self,data):
        sid,responded,exception=data
        if sid in self.bank.devices:
            m=self.slave_metrics.setdefault(sid,[0,0,0,'—'])
            if responded is None:m[0]+=1;m[3]=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            else:m[1]+=int(responded);m[2]+=int(exception)
            self.show_devices()
        self.service_status.set(f'从站串口服务：运行中 · 最近收到请求 ID {sid}（仅完整 CRC 合法帧）')
    def update_service(self):
        running=self.transport is not None and getattr(self,'mode',0)==1
        self.service_status.set('从站串口服务：运行中 · 等待主站请求' if running else '从站串口服务：未运行 · 配置允许响应不代表已通信')
    def copy_text(self,text):self.clipboard_clear();self.clipboard_append(text)
    def input_text(self,parent):
        text=tk.Text(parent,height=3,font=('Consolas',11),bg='white',fg=C['text'],wrap='word',bd=1,relief='solid');text.pack(fill='x',pady=6);return text
    def crc_ui(self):
        self.crc_history=[];self.crc_value='';self.crc_full=''
        p=self.panel(self.cp,'CRC16 / Modbus 计算工具');p.pack(fill='x');ttk.Label(p,text='输入不包含 CRC。仅进行本地计算与报文生成，不向串口发送。').pack(anchor='w')
        self.hexinput=self.input_text(p);self.hexinput.bind('<<Modified>>',self.crc_changed)
        examples=ttk.Frame(p);examples.pack(fill='x')
        for label,data in [('读取保持寄存器','01 03 00 00 00 02'),('读取输入寄存器','01 04 00 00 00 02'),('写单个寄存器','01 06 00 00 00 01'),('写多个寄存器','01 10 00 00 00 02 04 00 01 00 02')]:ttk.Button(examples,text=label,command=lambda b=data:self.fill_crc(b)).pack(side='left',padx=(0,8))
        bar=ttk.Frame(p);bar.pack(fill='x',pady=8)
        for label,fn in [('清空',lambda:self.fill_crc('')),('粘贴',self.paste_crc),('计算',lambda:self.analyze(True)),('复制 CRC',lambda:self.copy_text(self.crc_value)),('复制完整报文',lambda:self.copy_text(self.crc_full))]:ttk.Button(bar,text=label,command=fn).pack(side='left',padx=(0,8))
        cards=ttk.Frame(p);cards.pack(fill='x');self.crc_cards=[]
        for i,label in enumerate(('CRC16 数值','低字节','高字节','实际发送顺序')):
            cards.columnconfigure(i,weight=1);box=self.panel(cards,label)
            # 普通等宽卡片，统一主题。
            box.pack(side='left',fill='both',expand=True,padx=(0,8));var=tk.StringVar(value='—');self.crc_cards.append(var);ttk.Label(box,textvariable=var,style='Value.TLabel').pack(anchor='w')
        self.analysis=tk.StringVar(value='等待输入');ttk.Label(p,textvariable=self.analysis,wraplength=1100,style='Status.TLabel').pack(anchor='w',pady=10)
        full=self.panel(self.cp,'完整 RTU 报文');full.pack(fill='x',pady=8);self.full_label=tk.StringVar(value='—');ttk.Label(full,textvariable=self.full_label,font=('Consolas',11),wraplength=1050).pack(anchor='w')
        history=self.panel(self.cp,'最近计算记录（最多 30 条）');history.pack(fill='x');toolbar=ttk.Frame(history);toolbar.pack(fill='x')
        ttk.Button(toolbar,text='清空记录',command=self.clear_crc_history).pack(side='left');ttk.Button(toolbar,text='复制选中记录',command=self.copy_crc_history).pack(side='left',padx=8)
        self.crc_records=self.tree(history,('时间','原始 HEX','CRC 发送顺序','完整帧'),4);self.crc_records.pack(fill='x',pady=6)
    def fill_crc(self,text):self.hexinput.delete('1.0','end');self.hexinput.insert('1.0',text);self.analyze()
    def paste_crc(self):
        try:self.fill_crc(self.clipboard_get())
        except tk.TclError:self.analysis.set('剪贴板没有可用文本')
    def crc_changed(self,event=None):
        if self.hexinput.edit_modified():self.hexinput.edit_modified(False);self.analyze()
    def analyze(self,record=False):
        try:
            b=hex_bytes(self.hexinput.get('1.0','end'));c=crc16(b);wire=c.to_bytes(2,'little');self.crc_value=wire.hex(' ').upper();self.crc_full=seal(b).hex(' ').upper()
            for var,value in zip(self.crc_cards,(f'0x{c:04X}',f'{wire[0]:02X}',f'{wire[1]:02X}',self.crc_value)):var.set(value)
            self.full_label.set(self.crc_full);self.analysis.set(f'原始数据 {len(b)} 字节 · 完整报文 {len(b)+2} 字节 · CRC 低字节先发送')
            if record:
                row=(datetime.now().strftime('%H:%M:%S'),b.hex(' ').upper(),self.crc_value,self.crc_full);self.crc_history.append(row);self.crc_history=self.crc_history[-30:];self.crc_records.delete(*self.crc_records.get_children())
                for item in self.crc_history:self.crc_records.insert('','end',values=item)
        except ValueError as e:
            self.crc_value='';self.crc_full='';self.full_label.set('—');self.analysis.set(str(e))
            for var in self.crc_cards:var.set('—')
    def clear_crc_history(self):self.crc_history.clear();self.crc_records.delete(*self.crc_records.get_children())
    def copy_crc_history(self):self.copy_text('\n'.join(' | '.join(self.crc_records.item(i,'values')) for i in self.crc_records.selection()))
    def analysis_ui(self):
        p=self.panel(self.ap,'Modbus RTU 报文分析');p.pack(fill='x');ttk.Label(p,text='粘贴包含 CRC 的完整报文。仅解析本地数据，不改变串口状态。').pack(anchor='w');self.raw=self.input_text(p)
        bar=ttk.Frame(p);bar.pack(fill='x');self.parse_mode=tk.StringVar(value='自动识别');ttk.Combobox(bar,textvariable=self.parse_mode,values=['自动识别','请求帧','响应帧'],state='readonly',width=14).pack(side='left')
        for label,fn in [('分析',self.raw_analyze),('粘贴',self.paste_raw),('清空',lambda:self.raw.delete('1.0','end'))]:ttk.Button(bar,text=label,command=fn).pack(side='left',padx=8)
        self.raw_result=tk.StringVar(value='等待输入完整报文');ttk.Label(p,textvariable=self.raw_result,wraplength=1050).pack(anchor='w',pady=8)
        fields=self.panel(self.ap,'报文字段');fields.pack(fill='x',pady=8);self.fieldtree=self.tree(fields,('字段','解析内容'),12);self.fieldtree.column('字段',width=230);self.fieldtree.column('解析内容',width=850);self.fieldtree.pack(fill='x')
        for i,color in enumerate(('#FFF0F6','#EDF3FC','#EEF8F0','#FFF5E4')):self.fieldtree.tag_configure(f'field{i}',background=color)
    def paste_raw(self):
        try:self.raw.delete('1.0','end');self.raw.insert('1.0',self.clipboard_get());self.raw_analyze()
        except tk.TclError:self.raw_result.set('剪贴板没有可用文本')
    def raw_analyze(self):
        self.fieldtree.delete(*self.fieldtree.get_children())
        try:
            b=hex_bytes(self.raw.get('1.0','end'));rows=analyze_frame(b,self.parse_mode.get())
            for i,row in enumerate(rows):self.fieldtree.insert('','end',values=row,tags=(f'field{i%4}',))
            self.raw_result.set('CRC 正确' if valid(b) else 'CRC 错误：请对照实际与计算 CRC 字段')
        except ValueError as e:self.raw_result.set(str(e))
    def install_log_menu(self):
        menu=tk.Menu(self,tearoff=False)
        for label,fn in [('复制完整报文',self.copy),('发送到CRC16工具',self.log_to_crc),('发送到报文分析页面',self.log_to_analysis),('查看报文详情',self.detail)]:menu.add_command(label=label,command=fn)
        def popup(event):
            item=self.monitor.identify_row(event.y)
            if not item:return
            self.monitor.selection_set(item);menu.tk_popup(event.x_root,event.y_root)
        self.monitor.bind('<Button-3>',popup);self.log_menu=menu
    def selected_log(self):
        ids=self.monitor.selection()
        if not ids:return None
        try:return hex_bytes(self.monitor.item(ids[0],'values')[2])
        except ValueError:return None
    def log_to_crc(self):
        b=self.selected_log()
        if b is None or len(b)<4:return
        self.select_page(2);self.fill_crc(b[:-2].hex(' '))
        self.analysis.set(self.analysis.get()+(' · 来源 CRC 校验错误，已按字段移除末两字节' if not valid(b) else ''))
    def log_to_analysis(self):
        b=self.selected_log()
        if b is None:return
        self.select_page(3);self.raw.delete('1.0','end');self.raw.insert('1.0',b.hex(' '));self.parse_mode.set('自动识别');self.raw_analyze()
