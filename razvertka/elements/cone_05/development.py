"""Independent neutral-surface reference for the two-profile API7 trial.

Coordinates are complex millimetres with the seam generator on +X. A
station consists of the two neutral points under the outer sketch ends.
This is not a cutter file: v24's end treatment has to be measured first.
"""
import math

from .profile import landing, lip_circle, profiles


def _advance(p, r, frame, start, end, step):
    """Integrate the lower rim position and generator angle by RK4."""
    def derivative(t, angle):
        # g is the generator length per unit height, w the length of
        # its cross product with the horizontal unit tangent.
        g = p.generator(t)/p.height
        w = math.hypot(1., p.k-p.u*math.cos(t))
        tangent = -r*p.u*math.sin(t)/g
        across = r*w/g - .5*p.thickness*g/(w*w)
        return complex(tangent,across)*complex(math.cos(angle),math.sin(angle)), -p.k*w/(g*g)

    point, angle = frame
    count = max(1,math.ceil(abs(end-start)/step))
    dt = (end-start)/count
    for i in range(count):
        t = start+i*dt
        a,u = derivative(t,angle)
        b,v = derivative(t+dt/2,angle+dt*u/2)
        c,w = derivative(t+dt/2,angle+dt*v/2)
        d,x = derivative(t+dt,angle+dt*w)
        point += dt*(a+2*b+2*c+d)/6
        angle += dt*(u+2*v+2*w+x)/6
    return point,angle


def _point(p, frame, theta, height):
    origin, angle = frame
    return origin+complex(math.cos(angle),math.sin(angle))*p.generator(theta)*(height/p.height)


def develop(p, *, step=math.radians(.5), native=False):
    """Four contiguous pre-trim strips and 41 points of the intended cut.

    For eccentric sections, neutral points under circular outer edges
    are not circles. Do not use the mean neutral diameter to place the cut.
    """
    if not math.radians(.01) <= step <= math.radians(1.):
        raise ValueError("Шаг проверки должен быть от 0,01° до 1°.")
    wire,_ = profiles(p,native=native)
    frame = 0j,0.
    strips = []
    for arc in wire:
        before = frame
        start = math.radians(arc["start_deg"])
        span = math.radians(arc["sweep_deg"])
        count = math.ceil(span/step)
        stations = [strips[-1][-1] if strips else (0j,complex(p.generator(start)))]
        t = start
        for i in range(1,count+1):
            target = start+span*i/count
            frame = _advance(p,arc["radius"],frame,t,target,step)
            stations.append((frame[0],_point(p,frame,target,p.height)))
            t = target
        strips.append(stations)

    lip = lip_circle(p,native=native)
    cut = []
    for i in range(41):
        theta, height = landing(p,lip,p.height*(i/40))
        at = _advance(p,wire[-1]["radius"],before,lip.start,theta,step)
        cut.append(_point(p,at,theta,height))
    return strips, cut
