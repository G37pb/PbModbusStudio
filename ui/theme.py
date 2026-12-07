"""集中管理主题；业务代码不依赖具体配色。"""
COLORS=dict(bg='#FCF7FB',panel='#FFF9FC',primary='#D94B82',hover='#C73570',pressed='#B92A63',header='#F5CEE0',alternate='#FFF3F8',selected='#FBE3ED',border='#EAC6D7',text='#29232D',muted='#82727B',success='#219653',warning='#D99025',error='#D64545',tx='#EEF8F0',rx='#EDF3FC')
FONT=('Microsoft YaHei UI',10)

def apply(root):
    from tkinter import ttk
    c=COLORS; s=ttk.Style(root); s.theme_use('clam')
    s.configure('.',background=c['bg'],foreground=c['text'],font=FONT)
    for widget in ('TFrame','TLabel','TCheckbutton','TLabelframe','TLabelframe.Label'): s.configure(widget,background=c['panel'],foreground=c['text'])
    s.configure('TLabelframe',bordercolor=c['border'],relief='flat')
    s.configure('TEntry',fieldbackground='white',foreground=c['text'],bordercolor=c['border'],padding=5,insertcolor=c['text'])
    s.configure('TCombobox',fieldbackground='white',background='#FBE3ED',foreground=c['text'],arrowcolor=c['primary'],arrowsize=18,padding=5,bordercolor=c['border'])
    s.map('TCombobox',fieldbackground=[('readonly','white'),('disabled','#F4EDF1')],foreground=[('readonly',c['text'])],background=[('active','#F5CEE0'),('!active','#FBE3ED')])
    s.configure('TButton',background='#FFF0F6',foreground='#A62E60',bordercolor=c['border'],padding=(10,6),relief='flat')
    s.map('TButton',background=[('pressed','#F3C5D9'),('active','#FBE3ED')])
    s.configure('Primary.TButton',background=c['primary'],foreground='white')
    s.map('Primary.TButton',background=[('pressed',c['pressed']),('active',c['hover'])])
    s.configure('Treeview',background='white',fieldbackground='white',foreground=c['text'],rowheight=31,borderwidth=0,relief='flat')
    s.configure('Treeview.Heading',background=c['header'],foreground=c['text'],borderwidth=0,relief='flat',padding=5)
    s.map('Treeview',background=[('selected',c['selected'])],foreground=[('selected',c['text'])])
    s.configure('Muted.TLabel',foreground=c['muted']); s.configure('Value.TLabel',foreground=c['primary'],font=('Segoe UI',20,'bold'))
    s.configure('Status.TLabel',foreground=c['success'],font=('Microsoft YaHei UI',10,'bold'))
    root.option_add('*TCombobox*Listbox.background','white'); root.option_add('*TCombobox*Listbox.foreground',c['text']); root.option_add('*TCombobox*Listbox.selectBackground',c['selected'])
    # 使用状态图片替换 clam 的叉号指示器；图片由代码绘制，无外部资源依赖。
    import tkinter as tk
    def indicator(selected=False,hover=False,disabled=False):
        image=tk.PhotoImage(master=root,width=22,height=22)
        border='#BBBBBB' if disabled else c['primary']
        fill='#DDDDDD' if disabled else c['hover'] if selected and hover else c['primary'] if selected else '#FBE3ED' if hover else 'white'
        for y in range(2,20):
            inset=2 if y in (2,19) else 1 if y in (3,18) else 0
            for x in range(2+inset,20-inset):
                edge=y in (2,19) or x in (2+inset,19-inset)
                image.put(border if edge else fill,(x,y))
        if selected:
            for x,y in [(6+i,10+i) for i in range(4)]+[(9+i,13-i) for i in range(8)]:
                for dy in (0,1):image.put('white' if not disabled else '#AAAAAA',(x,y+dy))
        return image
    root.checkbox_images=[indicator(),indicator(True),indicator(False,True),indicator(True,True),indicator(False,False,True),indicator(True,False,True)]
    off,on,hover,onhover,disabled,ondisabled=root.checkbox_images
    s.element_create('Sakura.Check.indicator','image',off,('disabled','selected',ondisabled),('disabled',disabled),('active','selected',onhover),('selected',on),('active',hover),width=22,sticky='')
    s.layout('TCheckbutton',[('Checkbutton.padding',{'sticky':'nswe','children':[('Sakura.Check.indicator',{'side':'left','sticky':''}),('Checkbutton.label',{'side':'left','sticky':'nswe'})]})])

