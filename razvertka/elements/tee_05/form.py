"""The axial and tilted outlets, their cutting plane and independent seam controls."""
import math

from razvertka.ui.three_pipes import _fmt,seam_view
from ..cylinder_01.adapter import _number
from ..tee_04.adapter import Leg
from ..tee_04.form import ForkForm
from .geometry import junction,slopes


def change_basis(values,target):
    v = {k:_number(values[k],k) for k in ('Dtr','dtr','Ltr','dp','Lp','s')}
    b,p = slopes(dict(v,basis=values['basis']))
    shift = (2 if target=='outer' else -2)*v['s']
    return v['Dtr']+shift/math.cos(b),v['dtr']+shift/math.cos(b),v['dp']+shift/math.cos(p)


class AsymForm(ForkForm):
    defaults = dict(basis='outer',Dtr=300.,dtr=160.,Ltr=400.,dp=140.,Lp=380.,
                    Ar=50.,s=2.,L=6.,B1=180.,B2=180.)
    labels = dict(Dtr='Основание',dtr='Центральный торец',Ltr='Высота по оси',
                  dp='Наклонный торец',Lp='Длина по наклону',Ar='Между осями, °',
                  s='Толщина стенки',L='Нахлёст',B1='Центральный шов, °',B2='Наклонный шов, °')
    diameters = ('Dtr','dtr','dp')
    convert = staticmethod(change_basis)

    @staticmethod
    def sizes(layout):
        cut = junction(layout.inputs)
        return (f'Срез E34   {_fmt(cut.angle)}°    ·    Смещение   {_fmt(cut.offset)} мм'
                f'    ·    Уступ внутри по расчёту   ≈ {_fmt(cut.step)} мм')

    @staticmethod
    def draw(canvas,w,h,layout):
        draw_tee(canvas,w,h,layout)


def draw_tee(canvas,w,h,layout):
    v = layout.inputs
    tr,p = (Leg().prepare(dict(m.inputs)).geometry for m in layout.members)
    ink,guide,seam = '#075f9c','#6689a8','#b44b0b'
    angle = math.radians(v['Ar'])
    a,b = math.sin(angle),math.cos(angle)
    x0 = layout.joints[0].center[0]
    radius,tip,end = tr.bottom/2,tr.top/2,p.top/2
    high = (radius+x0)/(tr.k+1/tr.slopes[1])
    peak = (-radius+high*tr.k,high)
    px,pz = -v['Lp']*a,v['Lp']*b
    left = (px-end*b,pz-end*a)
    right = (px+end*b,pz+end*a)
    reach = (end+p.k*v['Lp'])/(b+p.k*a)
    margin = max(reach*b,end)
    low = min(-reach,px-margin*b)
    top = max(tr.height,right[1])
    height = max(h-128,150.)
    scale = min((w-112)/(radius-low),(height-76)/top,
                (height-50-12*a)/(top+margin*a))
    cx = (w-6-scale*(radius+low))/2
    cy = min((height+scale*top)/2,height-12-(margin*scale+12)*a)

    def point(x,z):
        return cx+scale*x,cy-scale*z

    def label(x,y,name,color=ink):
        canvas.create_text(x,y,text=name,fill=color,font=('Segoe UI',9,'bold'))

    def dim(start,finish,name,dx,dy):
        canvas.create_line(*start,*finish,fill=ink,arrow='both',arrowshape=(5,6,2))
        label((start[0]+finish[0])/2+dx,(start[1]+finish[1])/2+dy,name)

    base,top_joint = point(x0,0.),point(*peak)
    canvas.create_polygon(base,point(radius,0.),point(tip,tr.height),point(-tip,tr.height),
                          top_joint,fill='#dcedf7',outline=ink,width=2)
    canvas.create_polygon(base,point(-reach,0.),point(*left),point(*right),top_joint,
                          fill='#c6e3f3',outline=ink,width=2)
    canvas.create_line(*base,*top_joint,fill=seam,width=2)
    canvas.create_line(cx,cy+5,cx,cy-tr.height*scale-6,fill=guide,dash=(5,3))
    canvas.create_line(cx,cy,*point(px,pz),fill=guide,dash=(5,3))
    length = min(.62*scale*v['Lp'],.6*scale*tr.height,62.)
    canvas.create_arc(cx-length,cy-length,cx+length,cy+length,
                      start=90.,extent=v['Ar'],style='arc',outline=ink)
    label(cx-(length+15)*math.sin(angle*.78)-4,cy-(length+15)*math.cos(angle*.78),'Ar')

    y = cy-scale*tr.height
    x = cx+scale*radius+12
    dim((cx-tip*scale,y-10),(cx+tip*scale,y-10),'dtr',0,-12)
    dim((x,y),(x,cy),'Ltr',14,0)
    dim((cx-radius*scale,cy+12),(cx+radius*scale,cy+12),'Dtr',0,13)
    l,r = point(*left),point(*right)
    dim((l[0]-10*a,l[1]-10*b),(r[0]-10*a,r[1]-10*b),'dp',-15*a,-15*b)
    gap = margin*scale+12
    dim((cx-gap*b,cy+gap*a),(cx+px*scale-gap*b,cy-pz*scale+gap*a),'Lp',-15*b,15*a)

    canvas.create_line(15,h-126,w-15,h-126,fill='#cbdfe9')
    label(w/2,h-109,'Швы   ·   центральный и наклонный',seam)
    for i,m in enumerate(layout.members):
        seam_view(canvas,1.5*w,h,i,m)
