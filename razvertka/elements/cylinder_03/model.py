"""Native section cuts and geometric checks specific to type 3."""
from dataclasses import replace
import math

from razvertka.elements.cylinder_01.reader import TOL
from razvertka.elements.cylinder_02.geometry import rotate
from razvertka.elements.cylinder_02.model import apply_cut, build_trimmed, flat_vertices
from ruled_lap_v24 import check_bodies, checked, coords, model_objects


def trim(com, context, part, p, roles, *,
         names=("Верхний срез", "Поворот нижнего среза", "Нижний срез")):
    q = com.query
    apply_cut(com, context, part, p, roles, "slope", part.DefaultObject(2),
              p.contour(False), names[0])
    context.session.assert_current()
    if not context.before:
        planes = q(part, "IAuxiliaryGeomContainer").Planes3D
        plane = q(planes.Add(15), "IPlane3DByAngle")
        plane.BasePlane = part.DefaultObject(2)
        plane.BaseLine = part.DefaultObject(73)
        plane.Name = names[1]
        roles["lowerPlane"] = q(plane, "IModelObject")
    else:
        plane = q(roles["lowerPlane"], "IPlane3DByAngle")
    plane.Direction = True
    plane.Angle = p.rotation
    checked(plane.Update() and plane.Valid, "Поворот плоскости среза")
    apply_cut(com, context, part, p, roles, "lower", plane,
              p.contour(True), names[2])


def check_folded(com, part, roles, p):
    check_bodies(com, roles["shell"])
    for i, role in enumerate(("slopeCut", "lowerCut")):
        feature = com.query(roles[role], "IFeature7")
        section = model_objects(com, feature, 6, "IFace")
        checked(len(section) == 4, "Четыре участка каждого торца")
        dx, dy = (rotate((p.slopes[1], 0.), math.radians(p.rotation))
                  if i else (-p.slopes[0], 0.))
        for face in section:
            x, y, z = coords(face.GetPoint(.5, .5))
            nx, ny, nz = coords(face.GetNormal(.5, .5))
            checked(face.IsPlanar and abs(z-p.limits(x, y)[i]) <= TOL
                    and math.hypot(nx+dx*nz, ny+dy*nz) < 1e-6, "Положение плоскости среза")

    faces = model_objects(com, com.query(part, "IFeature7"), 6, "IFace")
    walls = [f for f in faces if f.IsCylinder]
    pair = None
    for i in (*range(1, 41), 0):
        x, y = p.contact(i/40)
        upper, lower = p.limits(x, y)
        for z in (upper, (upper+lower)/2, lower):
            at = {j for j, f in enumerate(walls) if 0 <= f.GetDistanceToPoint(x, y, z) <= TOL}
            pair = at if pair is None else pair & at
            checked(len(pair) == 2, "Контакт нахлёста между двумя срезами")

    x, y = rotate(((p.diameter-p.thickness)/2, 0.), math.radians(p.seam_angle))
    z = sum(p.limits(x, y))/2
    fixed = [f for f in faces if f.IsPlanar and 0 <= f.GetDistanceToPoint(x, y, z) <= TOL]
    checked(len(fixed) == 1, "Продольная грань между срезами")
    return fixed[0]


def check_development(com, part, p):
    vertices = flat_vertices(com, part, p)
    for i in (0, 1):
        for z in p.limits(*p.contact(i)):
            point = (p.diameter/2-i*p.thickness, i*p.blank_length, p.stock-z)
            checked(min(math.dist(point, v) for v in vertices) <= TOL,
                    "Положение обоих срезов на кромках развёртки")


def build(context, p, roles):
    if context.before:
        p = replace(p, shift=context.before.measurement.shift)
    return build_trimmed(context, p, roles, trim, check_folded, check_development)
