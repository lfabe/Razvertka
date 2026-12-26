"""Read the sizes from two unordered sketch contours and paired ruling ends."""
from math import atan2, degrees, dist, isfinite, tau
from statistics import median

from ..cone_05.trim import SPLIT_FRACTION
from ..section import match_profile, TOL
from .geometry import Transition


def guide_points(layout):
    """API7 stores each pair in the order bottom, top, starting at the seam."""
    points = []
    for wire,z in zip(layout.profiles,(0.,layout.height)):
        points.append([(*wire[0].start,z),*((*seg.end,z) for seg in wire)])
    return tuple(pt for pair in zip(*points) for pt in pair)


def _center(wire):
    flats = [piece for piece in wire if not piece.arc]
    if len(flats)!=4 or len(wire)!=21:
        raise ValueError('Ожидаются четыре прямых участка и семнадцать дуг на каждом торце.')
    x,y = zip(*(point for seg in flats for point in (seg.start,seg.end)))
    return ((max(x)+min(x))/2,(max(y)+min(y))/2),max(x)-min(x),max(y)-min(y)


def _azimuth(pt,center):
    return atan2(pt[1]-center[1],pt[0]-center[0])


def recover(layout_type,profiles,rulings,s):
    if len(rulings)!=44 or len(profiles)!=2 or not all(isfinite(x) for pt in rulings for x in pt):
        raise ValueError('Проверьте число и расположение образующих.')
    i = layout_type.round_index
    circle,rect = profiles[i],profiles[1-i]
    (u,v),_,_ = _center(profiles[0])
    (x,y),_,_ = _center(profiles[1])
    if dist((u,v),(0.,0.))>TOL:
        raise ValueError('Смещён центр основания перехода.')
    center,d,b = _center(circle)
    if abs(d-b)>TOL:
        raise ValueError('Отклонение размеров круглого торца по X и Y.')
    _,a,b = _center(rect)
    # Thirteen of the seventeen arcs have the unmodified corner radius.
    r = median(seg.radius_at() for seg in rect if seg.arc)
    d += layout_type.diameter_loss()
    # The seven decimals of a stored ruling fingerprint are sufficient to
    # identify the arc, but can change the azimuth on a small opening.
    origins = [pt for seg in circle if seg.arc and dist(seg.center,center)<=TOL
               for pt in (seg.start,seg.end) if dist(pt,rulings[i][:2])<=TOL]
    if len(origins)!=1:
        raise ValueError('Не определено начало шва на круглом торце.')
    f = _azimuth(origins[0],center)
    # The final arc belongs to the untrimmed stock. Its own centre differs
    # from that of the circle. The split angle gives the intended lap.
    start,end = rulings[i-4],rulings[i-2]
    last = [_azimuth(p,seg.center) for seg in circle if seg.arc
            for p,q in ((seg.start,seg.end),(seg.end,seg.start))
            if dist(p,start[:2])<=TOL and dist(q,end[:2])<=TOL]
    if len(last)!=1:
        raise ValueError('Не определена площадка подрезки нахлёста.')
    delta = (last[0]-f)%tau
    width = d*delta/(2*SPLIT_FRACTION)
    t = layout_type(Transition(a,b,d,rulings[1][2],x,y,r,degrees(f)%360.,s,width))
    for expected,seen in zip(t.profiles,profiles):
        match_profile(expected,seen)
    if any(dist(pt,raw[:3])>TOL for pt,raw in zip(guide_points(t),rulings)):
        raise ValueError('Профиль и образующие обечайки не согласованы.')
    return t
