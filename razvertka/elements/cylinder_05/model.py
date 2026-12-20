"""Orient the shell on a native plane, trim it in ZX and verify both states."""
from dataclasses import replace
import math

from razvertka.elements.cylinder_01.reader import TOL
from razvertka.elements.cylinder_02.geometry import rotate
from razvertka.elements.cylinder_02.model import apply_cut, build_trimmed, flat_vertices
from ruled_lap_v24 import check_bodies, checked, coords, model_objects


def profile_plane(com, context, part, p, roles):
    q = com.query
    if context.before:
        plane = q(roles["axisPlane"], "IPlane3DByAngle")
        if abs(plane.Angle-(90.-p.inclination)) < 1e-9:
            return plane
    else:
        planes = q(part, "IAuxiliaryGeomContainer").Planes3D
        plane = q(planes.Add(15), "IPlane3DByAngle")
        plane.BasePlane = part.DefaultObject(1)
        plane.BaseLine = part.DefaultObject(72)
        plane.Name = "Наклон оси цилиндра"
    plane.Direction = True
    plane.Angle = 90.-p.inclination
    checked(plane.Update(), "Наклон плоскости профиля")
    if context.before:
        context.mark()
    checked(plane.Valid, "Плоскость профиля цилиндра")
    if not context.before:
        roles["axisPlane"] = q(plane, "IModelObject")
    return plane


def trim(com, context, part, p, roles):
    for upper, prefix, title in ((False, "base", "Нижний срез"), (True, "top", "Верхний срез")):
        context.session.assert_current()
        apply_cut(com, context, part, p, roles, prefix, part.DefaultObject(2),
                  p.contour(upper), title, allow_horizontal=True)


def check_folded(com, part, roles, p):
    check_bodies(com, roles["shell"])
    for i, role in enumerate(("baseCut", "topCut")):
        feature = com.query(roles[role], "IFeature7")
        section = model_objects(com, feature, 6, "IFace")
        checked(len(section) == 4, "Четыре участка торца наклонного цилиндра")
        slope = -p.slopes[0] if i else p.slopes[1]
        for face in section:
            u, _, w = p.local(*coords(face.GetPoint(.5, .5)))
            nu, nv, nw = p.local(*coords(face.GetNormal(.5, .5)))
            checked(face.IsPlanar and abs(w-p.limits(u)[i]) <= TOL
                    and math.hypot(nu+slope*nw, nv) < 1e-6, "Положение плоскости среза")

    faces = model_objects(com, com.query(part, "IFeature7"), 6, "IFace")
    walls = [f for f in faces if f.IsCylinder]
    pair = set(range(len(walls)))
    for i in range(41):
        u, v = p.contact(i/40)
        bottom, top = p.limits(u)
        for w in (bottom, (bottom+top)/2, top):
            point = p.world(u, v, w)
            pair = {j for j in pair if 0 <= walls[j].GetDistanceToPoint(*point) <= TOL}
            checked(len(pair) >= 2, "Контакт нахлёста между двумя срезами")
    checked(len(pair) == 2, "Две поверхности контакта нахлёста")
    u, v = rotate(((p.diameter-p.thickness)/2, 0.), math.radians(p.seam_angle))
    point = p.world(u, v, sum(p.limits(u))/2)
    fixed = [f for f in faces if f.IsPlanar and 0 <= f.GetDistanceToPoint(*point) <= TOL]
    checked(len(fixed) == 1, "Продольная грань между срезами")
    return fixed[0]


def check_development(com, part, p):
    vertices = flat_vertices(com, part, p, p.local)
    for i in (0, 1):
        for w in p.limits(p.contact(i)[0]):
            point = (p.diameter/2-i*p.thickness, i*p.blank_length, p.stock-w)
            checked(min(math.dist(point, v) for v in vertices) <= TOL,
                    "Положение обоих торцов на кромках развёртки")


def build(context, p, roles):
    if context.before:
        before = context.before.measurement
        p = replace(p, shift=before.shift, surplus=before.surplus)
    return build_trimmed(context, p, roles, trim, check_folded, check_development, profile_plane)
