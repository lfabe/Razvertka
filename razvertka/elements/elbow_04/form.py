"""Dimensioned axial view and seam selector for the reducing elbow."""
import math

from razvertka.ui.pipe import number
from ..cone_06.adapter import Cone6
from ..cylinder_02.adapter import ObliqueCylinder
from ..elbow_01.form import ElbowForm,_round_legend
from .geometry import Bend,outline


def _mm(value):
    return number(round(value,3)).replace('-', '−')


def _edge(member,p):
    if member.key==Cone6.key:
        for upper in (False,True):
            z = p.rim(upper,0.)
            yield member.pose.point((p.radius(z),0.,z))[:2]
    else:
        t = math.radians(member.inputs['B'])
        x,y = p.diameter/2*math.cos(t),p.diameter/2*math.sin(t)
        for z in (p.stock-p.height_at(x),p.stock):
            yield member.pose.point((x,y,z))[:2]


class DiffuserForm(ElbowForm):
    defaults = dict(basis='outer',D=300.,d=160.,s=2.,L=6.,R=400.,C=90.,l4=100.,l1=120.,
                    m=3,B1=90.,B2=90.,B3=90.,B4=90.,B5=90.)
    labels = dict(D='Диаметр входа',d='Диаметр выхода',s='Толщина стенки',L='Нахлёст',
                  R='Радиус поворота',C='Угол поворота, °',l4='Короткий вход',
                  l1='Короткий выход',m='Конических секторов')
    spans = ('D','d')
    basis_label = 'Диаметры'
    bases = (('outer','Наружные'),('inner','Внутренние'))

    def describe(self,layout):
        bend = Bend.from_inputs(layout.inputs)
        def center(m):
            p = ObliqueCylinder().prepare(dict(m.inputs)).geometry
            x,y,_ = m.pose.point((0.,0.,p.stock))
            return f'({_mm(x)} / {_mm(y)})'
        inlet,outlet = layout.members[0],layout.members[-1]
        return [f'Звеньев   {len(layout.members)}    ·    Полуугол конуса   {_mm(math.degrees(bend.beta))}°'
                f'    ·    Срез цилиндра   {_mm(math.degrees(bend.psi))}°',
                f'Центры торцов (X / Y), мм    Вход   {center(inlet)}    ·    Выход   {center(outlet)}']

    def diagram(self,c,w,h,layout,active):
        v = layout.inputs
        view = h-100
        members = layout.members
        shapes = [outline(layout,i) for i in range(len(members))]
        t,r = math.radians(v['C']),v['R']
        finish = r*math.cos(t),r*math.sin(t)
        xs,ys = zip((0.,0.),(r,0.),finish,*(pt for shape in shapes for pt in shape))
        scale = max(.01,min((w-94)/(max(xs)-min(xs)),(view-86)/(max(ys)-min(ys))))
        cx = (w-(max(xs)+min(xs))*scale)/2
        cy = (view+(max(ys)+min(ys))*scale)/2
        ink,guide,seam = '#075f9c','#7498b1','#b44b0b'

        def xy(p):
            return cx+p[0]*scale,cy-p[1]*scale
        def label(x,y,text):
            c.create_text(x,y,text=text,fill=ink,font=('Segoe UI',9,'bold'))
        def dim(a,b,direction,text):
            x,y = xy(a)
            u,z = xy(b)
            dx,dy = direction
            for i,j in ((x,y),(u,z)):
                c.create_line(i,j,i+18*dx,j+18*dy,fill=guide)
            c.create_line(x+dx*14,y+dy*14,u+dx*14,z+dy*14,fill=ink,
                          arrow='both',arrowshape=(4,5,2))
            label((x+u)/2+dx*28,(y+z)/2+dy*28,text)

        selected = next(i for i,m in enumerate(members) if m.role==active)
        for i,(m,poly) in enumerate(zip(members,shapes)):
            c.create_polygon(*map(xy,poly),fill='#badff7' if i==selected else '#dcedf7',
                             width=2 if i==selected else 1,outline=ink)
            obj = Cone6() if m.key==Cone6.key else ObliqueCylinder()
            p = obj.prepare(dict(m.inputs)).geometry
            a,b = _edge(m,p)
            front = math.sin(math.radians(m.inputs['B']))*(1 if i==0 else -1)
            c.create_line(*xy(a),*xy(b),fill=seam if i==selected else '#b58360',
                          width=2 if i==selected else 1,dash=(4,3) if front< -1.e-8 else ())

        c.create_line(cx,cy,*xy(finish),dash=(3,3),fill=guide)
        c.create_line(cx,cy,*xy((r,0.)),arrow='last',arrowshape=(5,6,2),fill=ink)
        ar = max(12.,(r-Bend.from_inputs(v).r)*scale*.45)
        label(cx+1.2*ar,cy+12,'R')
        c.create_arc(cx-ar,cy-ar,cx+ar,cy+ar,start=0.,extent=v['C'],style='arc',outline=ink)
        label(cx+(ar+11)*math.cos(t/2),cy-(ar+11)*math.sin(t/2),'C')
        for i,key,short in ((0,'D','l4'),(-1,'d','l1')):
            a,_,b,d = shapes[i]
            x,y,_ = members[i].pose.z
            u,z = (1.,0.) if i==0 else (math.cos(t),math.sin(t))
            inset = v['s'] if v['basis']=='inner' else 0.
            dim((d[0]+inset*u,d[1]+inset*z),(b[0]-inset*u,b[1]-inset*z),(x,-y),key)
            dim(d,a,(-u,z),short)
        _round_legend(c,w,h,layout,selected)
