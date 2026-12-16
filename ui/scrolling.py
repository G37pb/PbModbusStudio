"""每页独立 Canvas；一个本窗口 bindtag 明确分派滚轮，绝不 bind_all。"""
import tkinter as tk
from tkinter import ttk

class ScrollPage(ttk.Frame):
    def __init__(self,parent,background):
        super().__init__(parent)
        self.canvas=tk.Canvas(self,bg=background,highlightthickness=0)
        self.canvas.pack(side='left',fill='both',expand=True)
        bar=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview);bar.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=bar.set)
        self.fit_height=False
        self.content=ttk.Frame(self.canvas);self.item=self.canvas.create_window(0,0,window=self.content,anchor='nw')
        self.content.bind('<Configure>',self.resize);self.canvas.bind('<Configure>',self.resize)
    def resize(self,event=None):
        if not self.winfo_exists():return
        self.canvas.itemconfigure(self.item,width=self.canvas.winfo_width(),height=self.canvas.winfo_height() if self.fit_height else max(self.content.winfo_reqheight(),self.canvas.winfo_height()))
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

class WheelRouter:
    def __init__(self,root):
        self.root=root;self.tag=f'WheelRouter{id(root)}'
        root.bind_class(self.tag,'<MouseWheel>',self.wheel)
        root.bind_class(self.tag,'<Button-4>',self.wheel);root.bind_class(self.tag,'<Button-5>',self.wheel)
        root.bind('<Map>',self.install,add='+')
        self.attach(root)
    def attach(self,widget):
        tags=widget.bindtags()
        if self.tag not in tags:widget.bindtags((tags[0],self.tag,*tags[1:]))
        for child in widget.winfo_children():self.attach(child)
    def install(self,event):self.attach(event.widget)
    def wheel(self,event):
        widget=event.widget
        if isinstance(widget,ttk.Combobox):return None
        delta=getattr(event,'delta',0);num=getattr(event,'num',None)
        units=(-max(1,abs(delta)//120) if delta>0 else max(1,abs(delta)//120)) if delta else (-1 if num==4 else 1)
        current=widget; table=None;page=None
        while current is not None:
            if table is None and isinstance(current,(ttk.Treeview,tk.Text)):table=current
            if isinstance(current,ScrollPage):page=current;break
            current=getattr(current,'master',None)
        if table is not None:
            first,last=table.yview()
            if (units<0 and first>0.00001) or (units>0 and last<.99999):
                table.yview_scroll(units,'units');return 'break'
        if page is not None:page.canvas.yview_scroll(units*3,'units');return 'break'
        return 'break' if table is not None else None

class Tooltip:
    def __init__(self,widget,text):
        self.widget=widget;self.text=text;self.window=None;self.timer=None
        widget.bind('<Enter>',self.enter,add='+');widget.bind('<Leave>',self.hide,add='+');widget.bind('<ButtonPress>',self.hide,add='+')
    def enter(self,event):self.timer=self.widget.after(500,self.show)
    def show(self):
        self.timer=None
        if self.window:return
        self.window=tk.Toplevel(self.widget);self.window.overrideredirect(True);self.window.geometry(f'+{self.widget.winfo_rootx()}+{self.widget.winfo_rooty()+self.widget.winfo_height()+5}')
        tk.Label(self.window,text=self.text,bg='#FFF9FC',fg='#29232D',padx=9,pady=6,relief='solid',bd=1).pack()
    def hide(self,event=None):
        if self.timer:self.widget.after_cancel(self.timer);self.timer=None
        if self.window:self.window.destroy();self.window=None
