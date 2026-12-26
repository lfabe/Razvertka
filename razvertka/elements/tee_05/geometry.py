"""Intersect two different conical walls with a plane through their common edge."""
from dataclasses import dataclass
from math import asin,atan,atan2,cos,degrees,hypot,pi,radians,sin,sqrt,tan

from ..tee_04.geometry import taper


def slopes(v):
    """Use the smaller positive cone angle from the drawing in either basis."""
    d,length,h = v['dp'],v['Ltr'],v['Lp']
    if min(v['dtr'],d,h)<=0:
        raise ValueError('Проверьте dtr, dp и Lp. Нужны положительные размеры.')
    if not v['Dtr']>v['dtr'] or not length>=2*v['s']>0:
        raise ValueError('Требуются Dtr > dtr и Ltr ≥ 2s при положительной толщине.')
    b = atan(taper(v['Dtr']-v['dtr'],length,v['s']))
    q = v['dtr']/2*cos(b)+length*sin(b)
    if not d/2<q<hypot(h,d/2):
        raise ValueError('Не получается конический отвод. Проверьте dp и Lp.')
    p = asin(q/hypot(h,d/2))-atan2(d/2,h)
    # The alternative root gives a different cone for the same end sizes.
    outer = d/2+(v['s']/cos(p) if v['basis']=='inner' else 0.)
    if p<=0 or h*cos(p)-outer*sin(p)<=.001:
        raise ValueError('Увеличьте Lp для однозначного задания наклонного конуса.')
    return b,p


@dataclass(frozen=True)
class Section:
    """Y² = c - 2*d*t - g*t², t along the mating plane from the lower edge."""
    c: float
    d: float
    g: float

    def distance(self,sine):
        # Radial distance in the joint plane for t = r sin(theta).
        a = 1.+(self.g-1.)*sine*sine
        b = self.d*sine
        root = sqrt(b*b+a*self.c)
        return self.c/(root+b) if b>=0 else (root-b)/a


def section(r,u,e,k):
    slope = k*cos(e)
    q = Section(r*r-u*u,r*slope+u*sin(e),sin(e)**2-slope**2)
    if min(q.c,q.g)<=0 or r<=0:
        raise ValueError('Сечение выходит за стенку конуса. Проверьте Ar и диаметры.')
    return q


@dataclass(frozen=True)
class Junction:
    angle: float
    offset: float
    height: float
    central: float
    inclined: float
    step: float
    b: float
    p: float


def junction(v):
    """The two cones are tangent to the same sphere about the axes' intersection."""
    b,p = slopes(v)
    a,s = radians(v['Ar']),v['s']
    if not 0<v['Ar']<90:
        raise ValueError('Задайте угол между осями 0° < Ar < 90°.')
    r = v['dtr']/2+v['Ltr']*tan(b)
    q = v['dp']/2
    if v['basis']=='inner':
        r += s/cos(b)
        q += s/cos(p)
    e = atan2(cos(p)/cos(b)-cos(a),sin(a))
    if not 0<e<a:
        raise ValueError('Секущая плоскость вне развилки. Проверьте Ar.')
    x = r*sin(b-p)/sin(a)
    h = v['Lp']+x*sin(a)
    other = q+h*tan(p)
    outer,inner = [],[]
    for radius,u,angle,beta in ((r,-x,e,b),(other,x*cos(a),a-e,p)):
        outer.append(section(radius,u,angle,tan(beta)))
        inner.append(section(radius-s/cos(beta),u,angle,tan(beta)))
    largest = 0.
    for i in range(129):
        direction = sin(pi*i/128)
        l,rim = (c.distance(direction) for c in outer)
        u,w = (c.distance(direction) for c in inner)
        if abs(l-rim)>.001 or min(l,rim)-max(u,w)<=.001:
            raise ValueError('Нет контакта по стыку. Проверьте сечения и толщину.')
        largest = max(largest,abs(u-w))
    return Junction(degrees(e),x,h,r,other,largest,b,p)
