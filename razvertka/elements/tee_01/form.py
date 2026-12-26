"""Editable tee lengths, projected joint boundaries and independent seam angles."""
import math

from razvertka.composite.model import KitError
from razvertka.ui.three_pipes import ThreePipeControls, _fmt, joint_notice, seam_view
from .geometry import TITLES


_LABELS = dict(D='Диаметр',s='Толщина стенки',L='Нахлёст',
               L1='Длина патрубка 1',L2='Длина патрубка 2',L3='Длина патрубка 3',
               A='Между 2 и 3, °',B1='Шов патрубка 1, °',B2='Шов патрубка 2, °',B3='Шов патрубка 3, °')
_DEFAULTS = dict(basis='outer',D=200.,A=90.,L1=230.,L2=260.,L3=310.,s=2.,L=6.,
                 B1=24.,B2=144.,B3=264.)


class TeeForm:
    composite = True
    native_flat = False
    complete = True
    defaults = _DEFAULTS

    def __init__(self,element,before):
        self.element = element
        self.key = element.key
        self.title = f'{element.group}   /   {element.title}'
        self.editing = before is not None
        self.editable = element.editable_fields(before.origin if before else 'root')
        self.inputs = ({k:before.actual.get(k) for k in self.defaults} if before else self.defaults.copy())
        self.notice = joint_notice(before,TITLES,element.fields)
        self.poses = {k:v.pose for k,v in before.placements.items()} if before else {}
        self.measurements = before.measurements if before else None
        self.labels = {k:v for k,v in _LABELS.items() if k in element.fields}

    def evaluate(self,fields):
        try:
            layout = (self.element.plan_change(fields,self.measurements) if self.measurements
                      else self.element.prepare(fields))
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        v = layout.inputs
        outer = v['D'] + (2*v['s'] if v['basis']=='inner' else 0.)
        hint = [f"Наружный Ø {_fmt(outer)} мм    ·    Внутренний Ø {_fmt(outer-2*v['s'])} мм",
                self.cuts(v)]
        moved = [TITLES[m.role].lower() for m in layout.members if m.role in self.poses
                 and self.element.moved(self.poses[m.role],m.pose,layout)]
        if moved:
            hint.append('Переместятся — '+', '.join(moved))
        return {k:v[k] for k in self.editable},'\n'.join(hint),layout

    @staticmethod
    def cuts(v):
        return (f"Срезы 1–2 и 1–3    {_fmt(v['A']/4)}°    ·    Срез 2–3    {_fmt(90.-v['A']/2)}°")

    def mount(self,parent,changed):
        return ThreePipeControls(parent,self,changed,self.labels,self.draw)

    @staticmethod
    def draw(canvas,w,h,layout):
        draw_tee(canvas,w,h,layout)
        seam_views(canvas,w,h,layout)


def seam_views(canvas,w,h,layout):
    canvas.create_line(15,h-126,w-15,h-126,fill='#cbdfe9')
    canvas.create_text(w/2,h-109,text='Швы   ·   вид со свободного торца к центру',
                       fill='#b44b0b',font=('Segoe UI',9,'bold'))
    for i,member in enumerate(layout.members):
        seam_view(canvas,w,h,i,member)


def draw_tee(canvas,w,h,layout):
    """Front projection. Each straight rail terminates on its own half of the cut."""
    v = layout.inputs
    ink,guide,seam = '#075f9c','#7498b1','#b44b0b'
    r = v['D']/2+(v['s'] if v['basis']=='inner' else 0.)
    def rail(member,u):
        c = member.inputs
        z = max(-u*math.tan(math.radians(c['C1'])),u*math.tan(math.radians(c['C2'])))
        return [tuple(u*x+l*d for x,d in zip(member.pose.x,member.pose.z))[:2] for l in (z,c['H'])]
    wires = []
    for m in layout.members:
        a,b = rail(m,-r)
        c,d = rail(m,r)
        wires.append([a,b,d,c,(0.,0.)])
    xs,ys = zip(*(pt for wire in wires for pt in wire))
    scale = min((w-56)/(max(xs)-min(xs)),(h-186)/(max(ys)-min(ys)))
    cx = w/2-scale*(min(xs)+max(xs))/2
    cy = (h-110)/2+scale*(min(ys)+max(ys))/2
    def point(pt):
        return cx+pt[0]*scale,cy-pt[1]*scale
    def label(x,y,name):
        canvas.create_text(x,y,text=name,fill=ink,font=('Segoe UI',9,'bold'))
    for i,(m,wire) in enumerate(zip(layout.members,wires)):
        canvas.create_polygon(*(point(pt) for pt in wire),fill=('#c6e3f3','#dcedf7','#dcedf7')[i],
                              outline=ink,width=2)
        angle = math.radians(m.inputs['B'])
        a,b = rail(m,r*math.cos(angle))
        canvas.create_line(*point(a),*point(b),fill=seam,width=2,
                           dash=(5,3) if math.sin(angle)<0. else ())
        end = point(rail(m,0.)[1])
        canvas.create_line(cx,cy,*end,dash=(6,3,1,3),fill=guide)
        dx,dy,_ = m.pose.z
        if i==0:
            label(end[0]+r*scale+16,end[1]+9,'L1')
        else:
            label(end[0]+17*dx,end[1]-15*dy,f'L{i+1}')
    y = point(wires[0][1])[1]-15
    rd = v['D']*scale/2
    canvas.create_line(cx-rd,y,cx+rd,y,fill=ink,arrow='both',arrowshape=(5,6,2))
    label(cx,y-11,'D')
    length = min(35.,.4*scale*min(v['L2'],v['L3']))
    canvas.create_arc(cx-length,cy-length,cx+length,cy+length,
                      start=270.-v['A']/2,extent=v['A'],style='arc',outline=ink)
    label(cx+12,cy+(length+9 if v['A']<135. else .55*length),'A')
