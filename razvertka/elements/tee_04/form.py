"""Front view, cone dimensions and two local seam controls for the symmetric fork."""
import math

from razvertka.composite.model import KitError
from razvertka.ui.pipe import number
from razvertka.ui.three_pipes import ThreePipeControls,_fmt,joint_notice,seam_view
from ..cylinder_01.adapter import _number
from .adapter import Leg
from .geometry import taper


def change_basis(values,target):
    big,small,length,s = (_number(values[k],k) for k in ('D','d','Lp','s'))
    k = taper(big-small,length,s)
    delta = (2 if target=='outer' else -2)*s*math.hypot(1.,k)
    return big+delta,small+delta


class ForkForm:
    composite = True
    native_flat = False
    complete = True
    diameters = ('D','d')
    convert = staticmethod(change_basis)
    defaults = dict(basis='outer',D=300.,d=160.,Lp=400.,Ar=30.,s=2.,L=6.,B1=180.,B2=180.)
    labels = dict(D='Диаметр основания',d='Диаметр торца',Lp='По оси звена',
                  Ar='От вертикали, °',s='Толщина стенки',L='Нахлёст',
                  B1='Шов слева, °',B2='Шов справа, °')

    def __init__(self,element,before):
        self.element = element
        self.key = element.key
        self.title = f'{element.group}   /   {element.title}'
        self.editing = before is not None
        self.editable = element.editable_fields(before.origin if before else 'root')
        self.inputs = ({k:before.actual.get(k) for k in self.defaults} if before else self.defaults.copy())
        self.notice = joint_notice(before,element.titles,element.fields)
        self.measurements = before.measurements if before else None
        self.poses = {k:v.pose for k,v in before.placements.items()} if before else {}

    def evaluate(self,fields):
        try:
            layout = (self.element.plan_change(fields,self.measurements) if self.measurements
                      else self.element.prepare(fields))
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        v = layout.inputs
        sizes = self.sizes(layout)
        moved = [self.element.titles[m.role].lower() for m in layout.members if m.role in self.poses
                 and self.element.moved(self.poses[m.role],m.pose,layout)]
        note = 'Изменится положение — '+', '.join(moved) if moved else 'Расположите оба нахлёста со стороны свободного края.'
        return {k:v[k] for k in self.editable},sizes+'\n'+note,layout

    @staticmethod
    def sizes(layout):
        v = layout.inputs
        p = Leg().prepare(dict(layout.members[0].inputs)).geometry
        return f"Между осями   {_fmt(2*v['Ar'])}°    ·    Наружный Ø в пересечении осей   {_fmt(p.bottom)} мм"

    def mount(self,parent,changed):
        return ForkControls(parent,self,changed,self.labels,self.draw)

    @staticmethod
    def draw(canvas,w,h,layout):
        draw_fork(canvas,w,h,layout)


class ForkControls(ThreePipeControls):
    def switch_basis(self,*_):
        target = self.basis.get()
        if target==self.previous:
            return
        values = {k:v.get() for k,v in self.fields.items()}
        values['basis'] = self.previous
        self.previous = target
        try:
            dims = self.page.convert(values,target)
        except (ValueError,ArithmeticError):
            dims = (None,)*len(self.page.diameters)
        for field,value in zip(self.page.diameters,dims):
            self.fields[field].set(number(value))


def draw_fork(canvas,w,h,layout):
    ink,guide,seam = '#075f9c','#7498b1','#b44b0b'
    v = layout.inputs
    p = Leg().prepare(dict(layout.members[0].inputs)).geometry
    angle = math.radians(v['Ar'])
    a,b = math.sin(angle),math.cos(angle)
    radius = p.top/2
    wide = p.bottom/(2*(b+a*p.k))
    peak = p.bottom/(2*(a+b*p.k))
    reach = max(wide,p.height*a+radius*b)
    high = max(peak,p.height*b+radius*a)
    width,height = .61*w,max(54.,h-130)
    scale = min((width-25)/(2*reach),(height-36)/high)
    cx,cy = width/2,(height+high*scale)/2

    def label(x,y,s,color=ink):
        canvas.create_text(x,y,text=s,fill=color,font=('Segoe UI',9,'bold'))

    def dim(x1,y1,x2,y2,name,dx,dy):
        canvas.create_line(x1,y1,x2,y2,fill=ink,arrow='both',arrowshape=(5,6,2))
        label((x1+x2)/2+dx,(y1+y2)/2+dy,name)

    def point(x,z):
        return cx+x*scale,cy-z*scale

    for sign,fill in ((-1,'#dcedf7'),(1,'#c6e3f3')):
        center = point(sign*p.height*a,p.height*b)
        free = [point(sign*(p.height*a+r*b),p.height*b-r*a) for r in (radius,-radius)]
        canvas.create_polygon(point(0.,0.),point(sign*wide,0.),*free,point(0.,peak),
                              fill=fill,outline=ink,width=2)
        canvas.create_line(cx,cy,*center,fill=guide,dash=(6,3,1,3))
    canvas.create_line(cx,cy,cx,cy-scale*peak,fill=seam,width=2)
    length = min(.66*scale*p.height,70.)
    canvas.create_line(cx,cy-scale*peak,cx,min(14.,cy-length-12),fill=guide,dash=(4,3))
    canvas.create_arc(cx-length,cy-length,cx+length,cy+length,
                      start=90.,extent=v['Ar'],style='arc',outline=ink)
    label(cx-(length+13)*math.sin(angle/2)-5,cy-(length+13)*math.cos(angle/2),'Ar')
    canvas.create_line(width+3,13,width+3,height-12,fill='#cbdfe9')

    # The end diameter belongs to a normal section, not to the oblique mouth.
    side = width+(w-width-26)/2
    k = min((w-width-55)/p.bottom,(height-74)/p.height)
    top,bottom = (height-k*p.height)/2,(height+k*p.height)/2
    r0,r1 = (p.bottom/2)*k,(p.top/2)*k
    canvas.create_polygon(side-r0,bottom,side-r1,top,side+r1,top,side+r0,bottom,
                          fill='#dcedf7',outline=ink,width=2)
    canvas.create_line(side,top-5,side,bottom+5,fill=guide,dash=(5,3))
    dim(side-k*v['D']/2,bottom+11,side+k*v['D']/2,bottom+11,'D',0,12)
    dim(side-k*v['d']/2,top-11,side+k*v['d']/2,top-11,'d',0,-12)
    dim(side+r0+11,top,side+r0+11,bottom,'Lp',13,0)
    canvas.create_line(15,h-126,w-15,h-126,fill='#cbdfe9')
    label(w/2,h-109,'Швы   ·   слева и справа',seam)
    for i,m in enumerate(layout.members):
        seam_view(canvas,1.5*w,h,i,m)
