"""Continuous neutral surface development, mm, K=0.5. Angles in radians."""
from cmath import rect
from dataclasses import dataclass
import math

from geometry import shell_profile


@dataclass(frozen=True)
class Line:
    start: complex
    end: complex


@dataclass(frozen=True)
class Arc:
    center: complex
    radius: float
    angle: float
    sweep: float

    @property
    def start(self):
        return self.center + rect(self.radius, self.angle)

    @property
    def end(self):
        return self.center + rect(self.radius, self.angle+self.sweep)


def _trace(point, a, b, depth=0):
    # Subdivide at both quarter points too, since the smooth ramp has an inflection.
    u, v = point(a), point(b)
    if all(abs(point(a+(b-a)*f) - (u+(v-u)*f)) <= .005 for f in (.25, .5, .75)):
        yield Line(u, v)
        return
    if depth >= 16:
        raise ValueError("Не достигнут допуск контура развёртки.")
    mid = (a+b)/2
    yield from _trace(point, a, mid, depth+1)
    yield from _trace(point, mid, b, depth+1)


def outline(cone):
    p = cone.shell
    b = math.sin(cone.half)
    n = cone.tip_neutral_radius
    length = p.height*p.s
    # Offset each sector along the shared generator to preserve tangency.
    center, angle = 0j, 0.
    outer = []
    for profile in shell_profile(p):
        radius = profile["radius"]/b-n
        if outer:
            center = outer[-1].end-rect(radius, angle)
        sweep = math.radians(profile["sweep_deg"])*b
        outer.append(Arc(center, radius, angle, sweep))
        angle += sweep
    main, first, second, lip = outer
    sector = lip.angle
    relief = main.radius-length
    # The cutter is drawn on the contact side. The opposite rim extends
    # by s*tan(A/2) along the developed generator at both ends.
    bevel = p.thickness*p.k
    if bevel >= length:
        raise ValueError("Недостаточно длины обечайки под нахлёст.")
    contact = lip.radius-length-bevel

    def direction(x):
        z = p.height-x/p.s
        return b*cone.width(z)/p.R(z)

    def point(x):
        return lip.center+rect(contact+x, sector+direction(x))

    if sector + b*p.lap/p.R(p.height) >= math.tau:
        raise ValueError("Развёртка может пересечь сама себя. Увеличьте h или уменьшите L.")
    bottom = Arc(lip.center, lip.radius, sector, direction(length+bevel))
    path = [Line(complex(n), main.start), main, first, second, bottom]
    xs = [length+bevel, bevel]
    if bevel < cone.runout*p.s < xs[0]:
        xs.insert(1, cone.runout*p.s)
    for a, z in zip(xs, xs[1:]):
        path.extend(_trace(point, a, z))
    turn = direction(bevel)
    if turn > 1e-12:
        path.append(Arc(lip.center, lip.radius-length, sector+turn, -turn))
    for arc in (second, first):
        path.append(Arc(arc.center, arc.radius-length, arc.angle+arc.sweep, -arc.sweep))
    # The upper sector and lifted transition separate at the seam stop.
    path.append(Arc(0j, relief, first.angle, sector-first.angle))
    path.append(Line(rect(relief, sector), rect(n, sector)))
    path.append(Arc(0j, n, sector, -sector))
    if any(not math.isfinite(abs(edge.start)) or abs(edge.start-edge.end) < 1e-9
           or abs(edge.end-next_edge.start) > 1e-6 for edge, next_edge in zip(path, path[1:]+path[:1])):
        raise ValueError("Не удалось замкнуть развёртку. Проверьте размеры конуса.")
    return path
