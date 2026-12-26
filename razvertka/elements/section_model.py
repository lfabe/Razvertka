"""Native straight pipes from an open, tangent XY section and two ZX cuts."""
from dataclasses import replace
import math
from types import SimpleNamespace

from razvertka.kompas_v24.section import set_profile
from ruled_lap_v24 import WindowsCom, check_bodies, check_flat, checked, coords, model_objects
from .cylinder_01.model import fold_shell, ruled_body, update_stock
from .cylinder_02.model import apply_cut, finish_trimmed
from .section import TOL


def check_vertices(p, vertices):
    """With the seam edge fixed, every strip boundary develops along the Y axis."""
    profile = p.profile()
    x, y = profile[0].start
    positions = [(seg, 0.) for seg in profile] + [(profile[-1], 1.)]
    for seg, t in positions:
        for depth in (0., p.s):
            folded_x, _ = seg.point(t, depth)
            for z in p.limits(folded_x):
                target = x-depth, y, z
                checked(any(math.dist(v, target)<=TOL for v in vertices),
                        "Кромки и границы сгибов на развёртке патрубка")
        if not t:
            y += seg.length(p.s/2)
    lengths = [v[1] for v in vertices]
    checked(abs(max(lengths)-min(lengths)-p.blank_length)<=TOL, "Длина развёртки патрубка")


def verify_flat(com, part, p):
    feature = com.query(part, "IFeature7")
    check_flat(com, feature, len(p.profile()), p)
    check_vertices(p, [coords(v.GetPoint()) for v in model_objects(com, feature, 8, "IVertex")
                       if v.IsTopologyVertex])


def contact_pair(walls, p):
    pair = set(range(len(walls)))
    for i in range(41):
        x, y = p.contact(i/40)
        z0, z1 = p.limits(x)
        for z in (z0, (z0+z1)/2, z1):
            pair = {j for j in pair if 0 <= walls[j].GetDistanceToPoint(x, y, z) <= TOL}
            checked(len(pair)>=2, "Непрерывный контакт вдоль полки от торца до торца")
    checked(len(pair)==2, "Две поверхности нахлёста")
    # Immediately beyond the lip there must be only the main wall.
    extra = min(3*TOL, (p.profile()[0].length()-p.L+TOL)/2)
    x, y = p.contact(1.+extra/p.L)
    for z in (z0, (z0+z1)/2, z1):
        checked(sum(0 <= walls[j].GetDistanceToPoint(x, y, z) <= TOL for j in pair)==1,
                "Окончание полки нахлёста")


def check_cut_plane(p, top, x, z, nx, ny, nz):
    slope = -p.slopes[0] if top else p.slopes[1]
    checked(abs(z-p.limits(x)[top])<=TOL and abs(ny)<1.e-6 and abs(nx+slope*nz)<1.e-6,
            "Плоскость верхнего среза" if top else "Плоскость нижнего среза")


def verify_folded(com, part, roles, p):
    check_bodies(com, roles["shell"])
    for top, key in ((False,"baseCut"), (True,"topCut")):
        caps = model_objects(com, com.query(roles[key], "IFeature7"), 6, "IFace")
        checked(len(caps)==len(p.profile()), "Число участков торца")
        for face in caps:
            checked(face.IsPlanar, "Плоские грани торца")
            x, _, z = coords(face.GetPoint(.5, .5))
            check_cut_plane(p, top, x, z, *coords(face.GetNormal(.5, .5)))
    faces = model_objects(com, com.query(part, "IFeature7"), 6, "IFace")
    planes = [f for f in faces if f.IsPlanar]
    contact_pair([f for f in planes if abs(coords(f.GetNormal(.5,.5))[0])>.999999], p)
    x, y = p.profile()[0].point(0., p.s/2)
    z = sum(p.limits(x))/2
    fixed = [f for f in planes if 0 <= f.GetDistanceToPoint(x,y,z) <= TOL]
    checked(len(fixed)==1, "Продольная грань у начала нахлёста")
    return fixed[0]


def build(context, p, roles, element):
    com = WindowsCom()
    q = com.query
    session = context.session
    session.assert_current()
    doc = session.document if context.before else context.create_part()
    native = q(doc, "IKompasDocument3D")
    part = native.TopPart
    container = q(part, "ISheetMetalContainer")
    if not context.before:
        sketch = q(q(part, "IModelContainer").Sketchs.Add(), "ISketch")
        sketch.Name = "Профиль патрубка"
        sketch.Plane = part.DefaultObject(1)
        checked(sketch.Update(), "Эскиз профиля патрубка")
        set_profile(com, sketch, p.profile())
        roles = ruled_body(com, container, p, sketch, element.title+" патрубок с нахлёстом")
    unfold = container.SheetMetalBendUnfoldParameters
    if context.before:
        m = context.before.measurement
        actual = element.geometry({k:getattr(m,k) for k in element.dimensions}, m.basis)
        p = replace(p, shift=m.shift)
        fold_shell(context, unfold)
        set_profile(com, roles["profile"], p.profile(), before=actual.profile(), mark=context.mark,
                    variable=element.key=="shaped.polygon")
        context.mark()
        update_stock(com, context, p, roles)
    for top, prefix, name in ((False,"base","Нижний срез"), (True,"top","Верхний срез")):
        session.assert_current()
        apply_cut(com, context, part, p, roles, prefix, part.DefaultObject(2),
                  p.contour(top), name, allow_horizontal=True, depth=p.cut_depth,
                  retry_depth=p.cut_depth/2+5.)
    return finish_trimmed(com, context, doc, native, part, unfold, roles, p, verify_folded, verify_flat,
                          view=SimpleNamespace(s=1., k=0.))
