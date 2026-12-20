"""One native extrusion keeps the two sections joined at the cylinder axis."""
from dataclasses import replace
import math

from razvertka.elements.cylinder_01.reader import TOL
from razvertka.elements.cylinder_02.model import (apply_cut, build_trimmed, check_contact,
                                                  flat_vertices)
from ruled_lap_v24 import check_bodies, checked, coords, model_objects


def trim(com, context, part, p, roles):
    apply_cut(com, context, part, p, roles, "ridge", part.DefaultObject(2),
              p.contour(), "Левый и правый срезы")


def check_folded(com, part, roles, p):
    check_bodies(com, roles["shell"])
    cut = com.query(roles["ridgeCut"], "IFeature7")
    sides = set()
    for face in model_objects(com, cut, 6, "IFace"):
        x, _, z = coords(face.GetPoint(.5, .5))
        nx, ny, nz = coords(face.GetNormal(.5, .5))
        slope = -p.slopes[0] if x < 0 else p.slopes[1]
        checked(face.IsPlanar and abs(z+p.height_at(x)-p.stock) <= TOL
                and math.hypot(nx+slope*nz, ny) <= 1e-6, "Грани левого и правого срезов")
        sides.add(x < 0)
    checked(len(sides) == 2, "Обе секущие плоскости")
    b = math.radians(p.seam_angle)
    joints = [t for t in (math.pi/2, 3*math.pi/2) if 0 < t-b < p.lap/(p.diameter/2)]
    return check_contact(com, part, p, joints)


def check_development(com, part, p):
    vertices = flat_vertices(com, part, p)
    for i, height in enumerate(p.ends):
        point = (p.diameter/2-i*p.thickness, i*p.blank_length, height)
        checked(min(math.dist(point, v) for v in vertices) <= TOL, "Высота кромки нахлёста")
    for inner in (False, True):
        x = p.diameter/2 - inner*p.thickness
        for station in p.crests(inner):
            point = (x, station, p.height)
            checked(min(math.dist(point, v) for v in vertices) <= TOL, "Стык участков развёртки")


def build(context, p, roles):
    if context.before:
        p = replace(p, margin=context.before.measurement.margin)
    return build_trimmed(context, p, roles, trim, check_folded, check_development)
