"""Two conical outlet shells with a common edge on the large end (ID 254)."""
from dataclasses import dataclass
import math

from ..cone_06.geometry import TiltedCone


def taper(delta,length,thickness):
    """Solve the drawing's quartic using the monotone equation for tan(beta)."""
    if not delta>0 or not length>=2*thickness>0:
        raise ValueError("Требуются D > d и Lp ≥ 2s при положительной толщине.")
    lo,hi = 0.,delta/(2*(length-thickness))
    for _ in range(60):
        k = (lo+hi)/2
        if 2*k*(length-thickness*k/math.hypot(1.,k)) < delta:
            lo = k
        else:
            hi = k
    return (lo+hi)/2


@dataclass(frozen=True)
class ForkPiece(TiltedCone):
    """The stock origin precedes the crease by datum. The top is square."""
    offset: float = 0.
    cut_name = "Свободный торец тройника"

    def __post_init__(self):
        if not all(math.isfinite(v) for v in vars(self).values()):
            raise ValueError("Размеры звена должны быть конечными числами.")
        if not self.bottom>self.top>0 or min(self.height,self.thickness,self.lap)<=0:
            raise ValueError("Требуются D > d > 0 и положительные длина, толщина и нахлёст.")
        if not (0<=self.tilt<90 and 0<self.opening-self.tilt<90 and 0<=self.seam<360):
            raise ValueError("Проверьте углы скосов и поворота шва.")
        if min(self.datum,self.margin+self.extra,self.radius(self.stock))<=.001:
            raise ValueError("Нет запаса у срезов конического звена.")
        if abs(self.offset)+self.step>=self.bottom/2-.001:
            raise ValueError("Линия перелома выходит за стенку звена.")
        end = self.top/2+self.step
        if max(self.plane_at(False,x) for x in (-end,end))>=self.datum+self.height-.001:
            raise ValueError("Срез достигает свободного торца. Увеличьте Lp или измените Ar.")
        shell = self.shell
        if max(map(abs,self.slopes))*self.k*math.hypot(1.,self.lap/shell.R(self.stock))>=1.:
            raise ValueError("Слишком крутой срез у нахлёста. Измените Ar или увеличьте Lp.")
        # Keep the transition and both edges off the mating bevel.
        radius = self.bottom/2-self.step if self.offset<0 else self.bottom/2+self.step
        bound = math.acos(self.offset/radius)
        start = math.degrees(bound+2*math.atan(shell.q))
        end = 360.-math.degrees(bound+self.lap/self.radius(self.stock))
        if not start<self.seam<end:
            raise ValueError(f"Шов попадает на стык. Укажите угол B между {start:.2f}° и {end:.2f}°.")

    @property
    def axial(self):
        return self.height

    @property
    def datum(self):
        return self.margin+self.shift

    @property
    def stock(self):
        return self.datum+self.height+self.margin+self.extra

    def plane_at(self,upper,u):
        if upper:
            return self.datum+self.height
        return self.datum+max(m*(u-self.offset) for m in self.slopes)

    def rim(self,upper,theta):
        if upper:
            return self.datum+self.height
        c = math.cos(theta+math.radians(self.seam))
        x = c*self.bottom/2-self.offset
        m = self.slopes[x>=0]
        return self.datum+m*x/(1+self.k*m*c)

    def crest_angles(self):
        ang = math.acos(2*self.offset/self.bottom)
        return tuple(sorted((a-math.radians(self.seam))%math.tau for a in (-ang,ang)))

    def contour(self,upper=True):
        if upper:
            return super().contour(True)
        dx,dy = self.direction
        r = self.extent
        close = max(self.stock,self.plane_at(False,r),self.plane_at(False,-r))+5.
        return [(x*dx,x*dy,self.plane_at(False,x)) for x in (-r,self.offset,r)]+[
            (r*dx,r*dy,close),(-r*dx,-r*dy,close)]

    def face_side(self,point,normal):
        x,y,z = point
        nx,ny,nz = normal
        dx,dy = self.direction
        if abs(z-self.datum-self.height)<=.001 and math.hypot(nx,ny)<1e-6:
            return 1
        u = dx*x+dy*y
        for m in self.slopes:
            if (abs(z-self.datum-m*(u-self.offset))<=.001 and
                    math.hypot(nx+nz*m*dx,ny+nz*m*dy)<1e-6):
                return 0
        raise ValueError("Грань тройника вне секущих плоскостей.")
