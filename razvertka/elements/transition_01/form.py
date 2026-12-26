"""Two projections of the transition and the selected longitudinal lap."""
from math import cos,pi,radians,sin

from razvertka.ui.pipe import number
from ..cylinder_01.form import CylinderForm


class TransitionForm(CylinderForm):
    bases = ('outer',)
    angle_fields = {'F'}
    basis_labels = ('Наружные размеры в мм',)
    units = 'X и Y от центра нижнего торца'
    fields = tuple((key,title,key) for key,title in (
        ('A','Ширина'),('B','Глубина'),('D','Диаметр'),('H','Высота'),
        ('X','Смещение по X'),('Y','Смещение по Y'),('R','Радиус снаружи'),
        ('F','Угол шва, °'),('s','Толщина листа'),('L','Нахлёст')))

    def defaults(self):
        return self.element.defaults

    def mount(self,parent,changed):
        controls = super().mount(parent,changed)
        controls.canvas.configure(width=372,height=380)
        for entry in controls.entries:
            entry.grid_configure(pady=2)
        return controls

    def parse(self,values,*,inner):
        if inner:
            raise ValueError('Для перехода укажите наружные размеры.')
        return super().parse(values,inner=False)

    @staticmethod
    def hint(t,inner):
        length = number(round(t.cone.generator(t.cone.b),3))
        return (f'Образующая шва {length} мм    ·    F от +X против часовой стрелки\n'
                'На круглом торце четыре прямых по 0,11 мм. Отклонение D менее 0,001 мм.')

    @staticmethod
    def draw(canvas,t,inner):
        w,h = canvas.winfo_width(),canvas.winfo_height()
        if w<225 or h<225:
            return
        _elevation(canvas,t,w,h*.4)
        canvas.create_line(14,h*.4,w-14,h*.4,fill='#cfdfec')
        _plan(canvas,t,w,h*.4,h)


INK,GUIDE,LAP = '#0063ac','#84a4bd','#b55413'


def _elevation(c,t,w,h):
    p = t.inputs
    radii = [p.A/2,p.A/2]
    radii[t.round_index] = p.D/2
    left = min(-radii[0],p.X-radii[1])
    right = max(radii[0],p.X+radii[1])
    scale = min((w-108)/(right-left),(h-39)/p.H)
    x = (w-(left+right)*scale)/2
    y = (h+p.H*scale)/2+(9 if t.round_index else -9)
    a,b = radii[0]*scale,radii[1]*scale
    u,v = x+p.X*scale,y-p.H*scale
    c.create_polygon(x-a,y,u-b,v,u+b,v,x+a,y,outline=INK,fill='#dcecf7',width=2)
    c.create_line(x,y+4,u,v-6,fill=GUIDE,dash=(3,3))
    x0,x1 = (x+seg[0].start[0]*scale for seg in t.profiles)
    c.create_line(x0,y,x1,v,fill=LAP,width=2)
    edge = max(x+a,u+b)+16
    c.create_line(edge,y,edge,v,fill=INK,arrow='both')
    c.create_text(edge+12,(y+v)/2,text='H',fill=INK)
    center,r,z,dy = (u,b,v,-1) if t.round_index else (x,a,y,1)
    c.create_line(center-r,z+dy*9,center+r,z+dy*9,fill=INK,arrow='both')
    c.create_text(center,z+dy*18,text='D',fill=INK)


def _plan(c,t,w,top,h):
    p = t.inputs
    x,y = t.rect
    u,v = t.circle
    left,right = min(x-p.A/2,u-p.D/2),max(x+p.A/2,u+p.D/2)
    low,high = min(y-p.B/2,v-p.D/2),max(y+p.B/2,v+p.D/2)
    scale = min((w-148)/(right-left),(h-top-61)/(high-low))
    dx = (w-24-(right+left)*scale)/2
    dy = (h+top+17+(low+high)*scale)/2

    def point(a,b):
        return dx+a*scale,dy-b*scale

    def outline():
        for k,(i,j) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
            for n in range(13):
                angle = (k+n/12)*pi/2
                yield point(x+i*(p.A/2-p.R)+p.R*cos(angle),y+j*(p.B/2-p.R)+p.R*sin(angle))

    c.create_polygon(*outline(),outline=INK,fill='#e0eef8',width=2)
    a,b = point(x-p.A/2,y+p.B/2)
    d,e = point(x+p.A/2,y-p.B/2)
    cx,cy = point(u,v)
    r = p.D*scale/2
    c.create_oval(cx-r,cy-r,cx+r,cy+r,outline=INK,width=2)
    lower,upper = ([seg for seg in wire if not seg.arc] for wire in t.profiles)
    for first,second in zip(lower,upper):
        c.create_line(*point(*first.start),*point(*second.start),fill=GUIDE)
        c.create_line(*point(*first.end),*point(*second.end),fill=GUIDE)
    for center in (t.rect,t.circle):
        px,py = point(*center)
        c.create_line(px-6,py,px+6,py,fill=GUIDE)
        c.create_line(px,py-6,px,py+6,fill=GUIDE)
    c.create_line(*point(*t.rect),*point(*t.circle),fill=GUIDE,dash=(3,3))
    # Keep dimension lines outside both openings, including an offset
    # circle surrounding the entire rectangular section.
    ax,ay,rx = min(a,cx-r)-12,min(b,cy-r)-12,max(d,cx+r)+14
    if ay<b-13:
        for px in (a,d):
            c.create_line(px,b-2,px,ay-3,fill=GUIDE)
    if ax<a-13:
        for py in (b,e):
            c.create_line(a-2,py,ax-3,py,fill=GUIDE)
    c.create_line(a,ay,d,ay,fill=INK,arrow='both')
    c.create_text((a+d)/2,ay-11,text='A',fill=INK)
    c.create_line(ax,b,ax,e,fill=INK,arrow='both')
    c.create_text(ax-12,(b+e)/2,text='B',fill=INK)
    c.create_line(d-.29*scale*p.R,b+.29*scale*p.R,rx,ay+3,fill=INK)
    c.create_text(rx+9,ay+3,text='R',fill=INK)
    endpoints = [point(*wire[0].start) for wire in t.profiles]
    c.create_line(*endpoints[0],*endpoints[1],fill=LAP,width=3)
    for px,py in endpoints:
        c.create_oval(px-2.8,py-2.8,px+2.8,py+2.8,fill=LAP,outline='#fff')
    x0,y0 = w-46,h-39
    c.create_line(x0-23,y0,x0+19,y0,arrow='last',fill=GUIDE)
    c.create_line(x0,y0+19,x0,y0-19,arrow='last',fill=GUIDE)
    c.create_text(x0+30,y0,text='+X',fill=INK)
    c.create_text(x0,y0-30,text='+Y',fill=INK)
    nx,ny = cos(radians(p.F)),-sin(radians(p.F))
    c.create_line(x0,y0,x0+22*nx,y0+22*ny,arrow='last',fill=LAP,width=2)
    tx = (1 if nx>0 else -1)*max(16,abs(32*nx))
    ty = (1 if ny>0 else -1)*max(16,abs(32*ny))
    c.create_text(x0+tx,y0+ty,text='F',fill=LAP)
