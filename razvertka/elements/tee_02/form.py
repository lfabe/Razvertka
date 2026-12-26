"""Axonometric view of a tee made from three perpendicular pipes."""
import math

from ..tee_01.form import TeeForm, seam_views


class SpatialForm(TeeForm):
    defaults = {k:v for k,v in TeeForm.defaults.items() if k!='A'}

    @staticmethod
    def cuts(v):
        return 'Два среза по 45° на каждом звене    ·    Поворот между срезами 90°'

    @staticmethod
    def draw(canvas,w,h,layout):
        projection(canvas,w,h,layout)
        seam_views(canvas,w,h,layout)


def projection(canvas,w,h,layout):
    # View along the space diagonal. The two half-ellipse joints on each
    # pipe project to straight segments meeting at the common centre.
    axes = ((0.,-1.),(-math.sqrt(3.)/2,.5),(math.sqrt(3.)/2,.5))
    ink,guide,seam = '#075f9c','#7498b1','#b44b0b'
    v = layout.inputs
    r = v['D']/2 + (v['s'] if v['basis']=='inner' else 0.)

    def project(i,angle,free):
        t = math.radians(angle)
        u,w = -r*math.cos(t),r*math.sin(t)
        z = layout.members[i].inputs['H'] if free else max(u,w)
        return tuple(u*x+w*y+z*d for x,y,d in zip(axes[i-1],axes[(i+1)%3],axes[i]))

    rings = [[project(i,t,True) for t in range(0,360,5)] for i in range(3)]
    xs,ys = zip(*(p for ring in rings for p in ring))
    scale = min((w-82)/(max(xs)-min(xs)),(h-188)/(max(ys)-min(ys)))
    cx = w/2-scale*(min(xs)+max(xs))/2
    cy = (h-126)/2-scale*(min(ys)+max(ys))/2
    def point(p):
        return cx+p[0]*scale,cy+p[1]*scale
    def label(x,y,text):
        canvas.create_text(x,y,text=text,fill=ink,font=('Segoe UI',9,'bold'))

    for i,(dx,dy) in enumerate(axes):
        leg = layout.members[i]
        wire = [project(i,t,end) for t,end in ((45,False),(45,True),(225,True),(225,False))]
        canvas.create_polygon(*(point(p) for p in wire),(cx,cy),fill=('#c6e3f3','#dcedf7','#d4e9f6')[i],
                              outline=ink,width=2)
        length = leg.inputs['H']*scale
        x,y = cx+dx*length,cy+dy*length
        a = leg.inputs['B']
        hidden = (a-45.)%360 > 180.
        canvas.create_line(*point(project(i,a,False)),*point(project(i,a,True)),
                           fill=seam,width=2,dash=(5,3) if hidden else ())
        ring = [point(p) for p in rings[i]]
        canvas.create_polygon(*ring,fill='white',outline=ink,width=2)
        canvas.create_line(cx,cy,x,y,dash=(6,3,1,3),fill=guide)
        if i:
            label(x+dx*(r*scale+22),y+dy*(r*scale+22),f'L{i+1}')
        else:
            label(max(u for u,_ in ring)+16,y+5,'L1')
            left,right = min(u for u,_ in ring),max(u for u,_ in ring)
            canvas.create_line(left,y,right,y,fill=ink,arrow='both',arrowshape=(5,6,2))
            label(x,min(t for _,t in ring)-13,'D')
    canvas.create_oval(cx-2.5,cy-2.5,cx+2.5,cy+2.5,fill=ink,outline='white')
