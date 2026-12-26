"""Two views of a straight profiled tube. Seam wall at +X, axis along Z."""
from .pipe import PipeControls, number


class SectionControls(PipeControls):
    basis_needs_dimensions = True

    def switch_basis(self, *_):
        p = self.params
        if p is not None:
            # The first field's write trace may already clear self.params.
            values = self.page.basis_values(p, self.inner.get())
            for k, value in values.items():
                self.fields[k].set(number(value))
        self.changed()


def draw_section(canvas, p, inner, left, right, bottom, top, *, labels=('A','B'), radius=None):
    w, h = canvas.winfo_width(), canvas.winfo_height()
    if min(w, h) < 100:
        return
    ink, guide, fill, seam = '#0063ac', '#7c9db5', '#d7e9f6', '#bf5100'
    font = ('Segoe UI', 10, 'bold')
    def text(x,y,label,color=ink):
        canvas.create_text(x,y,text=label,fill=color,font=font)
    def line(*points, color=guide, **options):
        canvas.create_line(*points,fill=color,**options)

    split = round(h*.54)
    scale = min((w-100)/(right+p.s-left), (split-47)/(top-bottom))
    if radius is not None:
        r = (radius[1]**2+radius[2]**2)**.5
        scale = min(scale,(split-36)/(2*r))
    def xy(x,y):
        return w/2-5+(x-(left+right)/2)*scale, (split+25)/2-(y-(top+bottom)/2)*scale

    def points(seg, depth):
        n = 36 if seg.arc else 1
        return [xy(*seg.point(i/n,depth)) for i in range(n+1)]

    outline = p.profile()
    def layer(depth):
        return [v for seg in outline for v in points(seg,depth)]
    outer, inside = layer(0.), layer(p.s)
    canvas.create_polygon(*(outer+inside[::-1]), fill=fill, outline='')
    line(*outer, color=guide if inner else ink, width=2)
    line(*inside, color=ink if inner else guide, width=2)
    for seg in outline[-3:]:
        line(*points(seg,0.),color=seam,width=3)
    x,y = xy(*p.contact(.5))
    x0,y0 = xy(left,bottom)
    x1,y1 = xy(right,top)
    line(x+3,y,x1+24,y,color=seam,arrow='first')
    text(x1+32,y,'L',seam)
    if radius is None:
        for u in (x0,x1):
            line(u,y1-3,u,y1-17)
        for v in (y0,y1):
            line(x0-3,v,x0-20,v)
        delta = p.s*scale if inner else 0.
        line(x0+delta,y1-12,x1-delta,y1-12,color=ink,arrow='both')
        line(x0-15,y0-delta,x0-15,y1+delta,color=ink,arrow='both')
        text((x0+x1)/2,y1-25,labels[0])
        text(x0-30,(y0+y1)/2,labels[1])
    else:
        # The circumcircle goes through the theoretical vertices before rounding.
        label, rx, ry = radius
        cx, cy = xy(0.,0.)
        r = (rx*rx+ry*ry)**.5*scale
        canvas.create_oval(cx-r,cy-r,cx+r,cy+r,outline=guide,dash=(5,3))
        tx,ty = xy(-rx,ry)
        line(cx,cy,tx,ty,color=ink,arrow='last')
        text((cx+tx)/2,(cy+ty)/2+12,label)
        line(cx-3,cy,cx+3,cy,color=ink)
        line(cx,cy-3,cx,cy+3,color=ink)

    line(12,split,w-12,split,color='#cddee9')
    lo, hi = p.limits(left)
    low, high = p.limits(right)
    scale = min((w-94)/(right-left),(h-split-50)/(max(hi,high)-min(lo,low)))
    cx, cy = w/2+4, (h+split)/2
    a, b = cx-(right-left)*scale/2, cx+(right-left)*scale/2
    def z(level):
        return cy-(level-(max(hi,high)+min(lo,low))/2)*scale
    canvas.create_polygon(a,z(hi),b,z(high),b,z(low),a,z(lo),fill=fill,outline=ink,width=2)
    line(b,z(high),b,z(low),color=seam,width=3)
    line(a-18,z(hi),a-3,z(hi))
    line(a-18,z(lo),a-3,z(lo))
    line(a-13,z(hi),a-13,z(lo),color=ink,arrow='both')
    text(a-28,(z(lo)+z(hi))/2,'H')
    for side,za,zb,name in ((-1,hi,high,'C1'),(1,lo,low,'C2')):
        line(a,z(za),b+10,z(za),dash=(4,3))
        text(b+16,z(zb)+side*10,name)
