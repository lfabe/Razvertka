"""Local seam angles on the end views, assembly lengths in the axial section."""
import math

from razvertka.composite.model import KitError
from razvertka.ui.pipe import number
from razvertka.ui.three_pipes import ThreePipeControls,_fmt,joint_notice,seam_view
from .adapter import TITLES


class BranchForm:
    composite = True
    native_flat = False
    complete = True
    defaults = dict(basis='outer',N=1,D=300.,d=120.,s=2.,L=6.,A=60.,C=15.,
                    L1=620.,L2=210.,L3=300.,L4=3.,L5=12.,B1=270.,B2=30.)
    labels = dict(D='Диаметр трубы',d='Диаметр отвода',s='Толщина стенки',L='Нахлёст',
                  A='Угол врезки, °',C='Смещение оси',L1='Длина трубы',L2='До оси врезки',
                  L3='Высота торца',L4='Добавка к радиусу',L5='Заход внутрь',
                  B1='Шов трубы, °',B2='Шов отвода, °')

    def __init__(self,element,before):
        self.element = element
        self.key = element.key
        self.title = f'{element.group}   /   {element.title}'
        self.editing = before is not None
        self.editable = element.editable_fields(before.origin if before else 'root')
        self.inputs = ({k:before.actual.get(k) for k in self.defaults} if before else self.defaults.copy())
        self.notice = joint_notice(before,TITLES,element.fields)
        self.poses = {k:v.pose for k,v in before.placements.items()} if before else {}

    def evaluate(self,fields):
        try:
            t = self.element.prepare(fields)
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        main,tap = t.members
        hint = [f"Отверстие   Ø {_fmt(2*main.inputs['Q'])} мм    ·    Радиус седловины   {_fmt(tap.inputs['Q'])} мм",
                'Две листовые детали с отдельными развёртками']
        if t.inputs['N']==1:
            s = t.inputs['s']
            outer = t.inputs['d']/2+(s if t.inputs['basis']=='inner' else 0.)
            gap = max(0.,main.inputs['Q']-outer-s)
            hint[-1] = f'Зазор у полки нахлёста   {_fmt(gap)} мм    ·    Две отдельные развёртки'
        moved = [TITLES[m.role].lower() for m in t.members if m.role in self.poses
                 and self.element.moved(self.poses[m.role],m.pose,t)]
        if moved:
            hint[-1] = 'Переместятся — '+', '.join(moved)
        return {k:t.inputs[k] for k in self.editable},'\n'.join(hint),t

    def mount(self,parent,changed):
        return BranchControls(parent,self,changed)

    @staticmethod
    def draw(canvas,w,h,layout):
        draw_branch(canvas,w,h,layout)


class BranchControls(ThreePipeControls):
    def __init__(self,parent,page,changed):
        import tkinter as tk
        from tkinter import ttk
        bar = ttk.Frame(parent)
        bar.pack(fill='x',pady=(0,8))
        self.mode = tk.IntVar(parent,value=page.inputs['N'] or 0)
        ttk.Label(bar,text='Исполнение',style='Strong.TLabel').pack(side='left')
        for n,label in ((1,'1   С заходом внутрь трубы'),(2,'2   По наружной поверхности')):
            btn = ttk.Radiobutton(bar,text=label,variable=self.mode,value=n)
            btn.pack(side='left',padx=(16,0))
            if 'N' not in page.editable:
                btn.state(['disabled'])
        body = ttk.Frame(parent)
        body.pack(fill='both',expand=True)
        super().__init__(body,page,changed,page.labels,page.draw)
        self.fields['N'] = self.mode
        self.last_mode = self.mode.get()
        self.inset = (['3','12'] if self.mode.get()==2 else
                      [self.fields[k].get() for k in ('L4','L5')])
        self.traces.append((self.mode,self.mode.trace_add('write',self.switch_fit)))
        self.set_access()

    def set_access(self):
        for k in ('L4','L5'):
            self.entries[k].state(['!readonly'] if self.mode.get()==1 and k in self.page.editable
                                  else ['readonly'])

    def switch_fit(self,*_):
        if self.last_mode==self.mode.get():
            return
        self.last_mode = self.mode.get()
        if self.mode.get()==2:
            self.inset = [self.fields[k].get() for k in ('L4','L5')]
        for k,value in zip(('L4','L5'),self.inset):
            self.fields[k].set('0' if self.mode.get()==2 else value)
        self.set_access()
        self.changed()

    def switch_basis(self,*_):
        basis = self.basis.get()
        if basis==self.previous:
            return
        self.previous = basis
        for k in ('D','d'):
            try:
                d,s = (float(self.fields[q].get().replace(',','.')) for q in (k,'s'))
                new = d+2*s*(1 if basis=='outer' else -1)
                if not math.isfinite(new):
                    raise ValueError
                self.fields[k].set(number(new))
            except ValueError:
                self.fields[k].set('')


def draw_branch(canvas,w,h,layout):
    v = layout.inputs
    ink,guide,seam = '#075f9c','#7498b1','#b44b0b'
    tap = layout.members[1]
    r = v['D']/2+(v['s'] if v['basis']=='inner' else 0.)
    d = v['d']/2+(v['s'] if v['basis']=='inner' else 0.)
    a,b = math.sin(math.radians(v['A'])),math.cos(math.radians(v['A']))
    length,x0,z = v['L1'],v['L2'],v['L3']
    tip = tap.pose.origin[0]
    right = max(length,tip+d*a)
    scale = min((w-80)/right,(h-278)/(r+z+d*b))
    left = (w-right*scale)/2
    cy = (h-217+(z+d*b-r)*scale)/2
    def point(x,y):
        return left+x*scale,cy-y*scale
    def title(x,y,name,color=ink):
        canvas.create_text(x,y,text=name,fill=color,font=('Segoe UI',9,'bold'))
    def dim(p,q,name,dx,dy):
        canvas.create_line(*p,*q,fill=ink,arrow='both',arrowshape=(5,6,2))
        title((p[0]+q[0])/2+dx,(p[1]+q[1])/2+dy,name)
    canvas.create_rectangle(*point(0,r),*point(length,-r),outline=ink,width=2,fill='#dcedf7')
    canvas.create_line(*point(0,0),*point(length,0),fill=guide,dash=(6,3,1,3))
    cuts = []
    for sign in (-1,1):
        height = math.sqrt(tap.inputs['Q']**2-v['C']**2)-v['L5']*a
        cuts.append(point(x0+(sign*d+b*height)/a,height))
    free = [point(tip+sign*d*a,z-sign*d*b) for sign in (-1,1)]
    canvas.create_polygon(cuts[0],*free,cuts[1],fill='#c6e3f3',outline=ink,width=2)
    canvas.create_line(*cuts[0],*cuts[1],fill=seam,width=2)
    canvas.create_line(*point(x0,0),*point(tip,z),fill=guide,dash=(6,3,1,3))
    half = v['d']/2
    dim(point(tip-half*a,z+half*b),point(tip+half*a,z-half*b),'d',8*b,-13*a)
    half = v['D']/2*scale
    dim((left-10,cy-half),(left-10,cy+half),'D',-12,0)
    x = left+right*scale+10
    dim((x,cy),(x,point(tip,z)[1]),'L3',15,0)
    y = cy+r*scale+13
    dim((left,y),(left+scale*length,y),'L1',0,11)
    dim((left,cy+8),(left+scale*x0,cy+8),'L2',0,11)
    x = point(x0,0)[0]
    arc = min(37.,scale*(length-x0)*.55)
    canvas.create_arc(x-arc,cy-arc,x+arc,cy+arc,start=0,extent=v['A'],style='arc',outline=ink)
    title(x+(arc+10)*math.cos(math.radians(v['A']/2)),cy-(arc+10)*math.sin(math.radians(v['A']/2)),'A')
    # The plan view is a transverse dimension diagram at the same X scale.
    y = h-167
    canvas.create_rectangle(left,y-22,left+length*scale,y+22,outline=ink,fill='#e4f1f9')
    canvas.create_line(left,y,left+length*scale,y,fill=guide,dash=(6,3,1,3))
    v0 = y-22*v['C']/r
    canvas.create_line(x,v0,left+tip*scale,v0,fill=seam,width=2)
    canvas.create_oval(x-3,v0-3,x+3,v0+3,fill=seam,outline='white')
    title(left+length*scale+14,y,'C',seam)
    canvas.create_line(15,h-126,w-15,h-126,fill='#cbdfe9')
    title(w/2,h-109,'Швы   ·   труба и ответвление',seam)
    for i,m in enumerate(layout.members):
        seam_view(canvas,1.5*w,h,i,m)
