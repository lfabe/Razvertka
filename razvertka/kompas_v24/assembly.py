"""External occurrences and folded sheet joints in KOMPAS v24."""
from dataclasses import replace
import math
from pathlib import Path

from ruled_lap_v24 import WindowsCom, coords, model_objects
from razvertka.catalog import application_catalog
from razvertka.composite.files import check_files, inspect_path
from razvertka.composite.joints import TOL, classify, seam_steps
from razvertka.composite.model import HalfJoint, KitError, Layout, Occurrence, Pose
from razvertka.composite.records import Link, Root, dump, element_for, match
from razvertka.composite.round_members import span
from razvertka.elements.straight_section import StraightSection
from .kit_session import Handle
from .kit_storage import read_envelope
from .session import ASSEMBLY


def _require(ok, message, role=None):
    if not ok:
        raise KitError('UNVERIFIED_ASSEMBLY', message, role)


def _pose_error(a, b, length):
    points = [(0., 0., 0.), (length, 0., 0.), (0., length, 0.), (0., 0., length)]
    return max(math.dist(a.point(p), b.point(p)) for p in points)


def _identity(root, link, child, name, *, editing=False):
    record = child.record
    step = child.revision-root.revision
    _require(child.parent == root.instance and child.role == link.role
             and child.root_file.casefold() == name.casefold()
             and record.element == link.key and record.instance == link.instance
             and step in ((0, 1) if editing else (0,))
             and 0 <= record.revision-link.revision <= step,
             'Не совпадает UUID, роль или ревизия звена.', link.role)


class _Assembly:
    def __init__(self, h):
        h.assert_current()
        _require(h.role == 'root' and h.document.DocumentType == ASSEMBLY, 'Ожидалась сборка.')
        self.h = h
        self.api = WindowsCom()
        self.native = self.api.query(h.document, 'IKompasDocument3D')
        self.top = self.native.TopPart
        self.ids = self.api.query(h.document, 'IKompasDocument1')

    def find(self, link, path):
        role = link.role
        self.h.assert_current()
        try:
            raw = self.ids.FindObjectById(link.occurrence, self.top)
            part = self.api.query(raw, 'IPart7')
        except Exception as exc:
            raise KitError('UNVERIFIED_LINK', 'Утрачена связь с вхождением.', role) from exc
        parts = self.top.Parts
        _require(part.Reference and any(parts.Part(i).Reference == part.Reference for i in range(parts.Count))
                 and self.ids.GetObjectId(part, self.top) == link.occurrence,
                 'Не подтверждён ID внешнего вхождения.', role)
        _require(not part.IsLocal and Path(part.FileName) == path and path.name.casefold() == link.file.casefold(),
                 'Вхождение ссылается на другой файл или папку.', role)
        feature = self.api.query(part, 'IFeature7')
        _require(part.Fixed and feature.Valid and not feature.Excluded and not part.LeftHandedCS,
                 'Не подтверждены фиксация и состояние звена.', role)
        return part

    def read(self, root, path, *, editing=False):
        dump(root)
        result, refs = {}, set()
        for link in root.links:
            file = path.parent/link.file
            part = self.find(link, file)
            _require(part.Reference not in refs, 'Повторное вхождение.', link.role)
            refs.add(part.Reference)
            child = self.h.owner.source(link.role, file)
            _identity(root, link, child, path.name, editing=editing)
            p = part.Placement
            pose = Pose(coords(p.GetOrigin()), *(coords(p.GetVector(i)) for i in (71, 72, 73)))
            result[link.role] = Occurrence(link.role, child.record.instance, child.record.element,
                                           link.occurrence, str(file), pose, part.Fixed)
        self.h.assert_current()
        return result

    def move(self, part, v, role):
        self.h.assert_current()
        matrix = (*v.x, 0., *v.y, 0., *v.z, 0., *v.origin, 1.)
        data = self.api.client.VARIANT(self.api.pc.VT_ARRAY | self.api.pc.VT_R8, matrix)
        # On a fixed occurrence v24 silently restores the old matrix on UpdatePlacement.
        try:
            part.Fixed = False
            _require(not part.Fixed and part.Placement.InitByMatrix3D(data),
                     'Не принято размещение.', role)
            part.UpdatePlacement(True)  # D01: False even after a successful update.
        finally:
            self.h.assert_current()
            part.Fixed = True


def inspect_assembly(h: Handle, root: Root, *, stored=None) -> dict:
    """Return actual poses, including displacements a later edit may correct."""
    view = _Assembly(h)
    stored = root if stored is None else stored
    _require(h.expected_path and read_envelope(h.document) == stored, 'Изменилась запись сборки.')
    actual = view.read(root, h.expected_path)
    _require(read_envelope(h.document) == stored, 'Запись изменилась при чтении сборки.')
    h.assert_current()
    return actual


def check_original(h, root, role, file):
    """A new relative name is admissible only if CAD already links the exact original."""
    view = _Assembly(h)
    link = next(l for l in root.links if l.role == role)
    _require(h.expected_path.parent == file.parent and read_envelope(h.document) == root
             and inspect_path(file.parent/link.file, missing=True) is None,
             'Не подтверждён путь исходной детали.', role)
    inspect_path(file)
    view.find(replace(link, file=file.name), file)
    h.assert_current()


def selected_part(h, link):
    from .tree import _items
    view = _Assembly(h)
    selected = _items(view.native.SelectionManager.SelectedObjects)
    _require(len(selected) == 1, 'Выделите одно вхождение в дереве сборки.', link.role)
    try:
        part = view.api.query(selected[0], 'IPart7')
        key = view.ids.GetObjectId(part, view.top)
    except Exception as exc:
        raise KitError('UNVERIFIED_LINK', 'Выберите вхождение звена.', link.role) from exc
    path = h.expected_path.parent/link.file
    found = view.find(replace(link, occurrence=key), path)
    parts = view.top.Parts
    _require(found.Reference == part.Reference and
             sum(Path(parts.Part(i).FileName) == path for i in range(parts.Count)) == 1,
             'Неоднозначное вхождение звена.', link.role)
    return key


def _positions(layout, actual):
    length = span(layout)
    for m in layout.members:
        error = _pose_error(actual[m.role].pose, m.pose, length)
        _require(error <= TOL, f'Ошибка положения звена {error:.6f} мм.', m.role)


def place(h: Handle, layout: Layout, files: dict, root: Root | None) -> tuple[Link, ...]:
    view = _Assembly(h)
    folder = check_files(files)
    path = files['root']
    _require(folder == h.owner._folder and set(files) == {'root', *(m.role for m in layout.members)},
             'Не подтверждён каталог сборки или список файлов.')
    children = {m.role: h.owner.source(m.role, files[m.role]) for m in layout.members}
    first = next(iter(children.values()))
    previous = {link.role: link for link in root.links} if root else {}
    _require(read_envelope(h.document) == root, 'Изменилась запись сборки.')
    if root is None:
        _require(not h.expected_path and not h.document.PathName and not view.top.Parts.Count
                 and first.revision == 1 and inspect_path(path, missing=True) is None,
                 'Требуется новая пустая сборка.')
    else:
        _require(h.expected_path == path and layout.key == root.key, 'Другая сборка.')
        view.read(root, path, editing=True)  # Validate every identity before moving any part.
    links = []
    for member in layout.members:
        role = member.role
        child = children[role]
        record = child.record
        old = previous.get(role)
        _require(child.root_file.casefold() == path.name.casefold() and
                 (root is None or (old and old.file.casefold() == files[role].name.casefold())),
                 'Изменился путь звена.', role)
        links.append(Link(role, record.instance, member.key, old.occurrence if old else role,
                          files[role].name, record.revision, member.pose))
    proposed = Root(2, root.algorithm if root else 1, layout.key, first.parent, first.revision,
                    layout.inputs, tuple(links))
    match(proposed, children)
    with h.borrow_input():
        for i, link in enumerate(links):
            h.assert_current()
            file = files[link.role]
            if root is None:
                part = view.top.Parts.AddFromFile(str(file), True, True)
                _require(part is not None, 'Не удалось вставить звено.', link.role)
                links[i] = replace(link, occurrence=view.ids.GetObjectId(part, view.top))
            else:
                part = view.find(link, file)
            view.move(part, link.pose, link.role)
        h.assert_current()
        _require(view.native.RebuildDocument(), 'Не подтверждено перестроение сборки.')
        proposed = replace(proposed, links=tuple(links))
        _positions(layout, view.read(proposed, path))
        _require(read_envelope(h.document) == root, 'Изменение записи во время размещения.')
    # Verification also runs before the first root envelope has been written.
    h.owner.pending_placement = (h, path, root, proposed)
    return proposed.links


def _separation(first, second):
    # Each pair bounds signed support distances over the entire end disk.
    # Geometric tolerance allows a small gap, not an overlap. Ignore only
    # roundoff of the analytical plane transforms (one hundredth of a micron or less).
    values = (*first, *second)
    _require(all(math.isfinite(x) for x in values), 'Не измерена плоскость.')
    error = max(max(map(abs, values)), max(values)-min(values))
    classify(0., first[1] > second[0]+1e-8, error)
    return error


def _difference(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _world_direction(pose, v):
    return tuple(math.sumprod(v, row) for row in zip(pose.x, pose.y, pose.z))


def _branch_ends(layout, member, pose):
    """Two cuts bound the same end. Both normals must point outwards."""
    role = member.role
    ends = {}
    for i,j in enumerate(layout.joints):
        if role not in (j.first,j.second):
            continue
        sign = 1 if j.first==role else -1
        _require(isinstance(j,HalfJoint) and sign*math.sumprod(j.normal,pose.z)<-1e-9
                 and sign not in ends,'Положение срезов тройника.',role)
        ends[sign] = (i,j.center,j.normal,sign)
    _require(set(ends)=={-1,1} and ends[1][1]==ends[-1][1],'Общий центр тройника.',role)
    axis = member.pose.z
    center = tuple(x+d*member.inputs['H'] for x,d in zip(ends[1][1],axis))
    ends[0] = (None,center,axis,1)
    return ends


def _split_arc(arc,radius,split):
    """Sample each side and the crest on both the base and the raised lip."""
    start = math.radians(arc['start_deg'])
    sweep = math.radians(arc['sweep_deg'])
    cx,cy = arc['center']
    a,b = split
    angle = math.atan2(b,a)
    ratio = -(a*cx+b*cy)/(math.hypot(a,b)*radius)
    bounds = {0.,sweep}
    if abs(ratio)<=1.:
        delta = math.acos(ratio)
        for root in (angle+delta,angle-delta):
            t = (root-start)%math.tau
            if 1e-10 < t < sweep-1e-10:
                bounds.add(t)
    cuts = sorted(bounds)
    for lo,hi in zip(cuts,cuts[1:]):
        # At a free edge on the crest only the adjacent facet exists.
        # An interior crest is visited from both neighbouring intervals.
        mid = (lo+hi)/2
        side = 1 if a*(cx+radius*math.cos(start+mid))+b*(cy+radius*math.sin(start+mid))>0 else -1
        for t in (mid,lo,hi):
            yield cx+radius*math.cos(start+t),cy+radius*math.sin(start+t),side


def _branch_profile(pose,ends,p,walls,caps,role):
    """Trace three real rims of a tee leg. A single arc can touch both cuts."""
    split = tuple(_local_z(pose,ends[1],x,y)-_local_z(pose,ends[-1],x,y)
                  for x,y in ((1.,0.),(0.,1.)))
    _require(math.hypot(*split)>1e-10,'Совпали плоскости срезов.',role)
    unused = {f.Reference for group in caps.values() for f in group}
    for arc in p.profile():
        for depth in (0.,p.thickness):
            radius = arc['radius']-depth
            matches = [f for f in walls if abs(f.Radius-radius)<=TOL]
            for x,y,facet in _split_arc(arc,radius,split):
                levels = {k:_local_z(pose,end,x,y) for k,end in ends.items()}
                low = max(levels[-1],levels[1])
                _require(low<levels[0],'Срез дошёл до свободного торца.',role)
                _require(low-levels[facet]<=1e-8,'Сместилась линия пересечения срезов.',role)
                for side,z in ((0,levels[0]),(facet,levels[facet])):
                    matches = [f for f in matches if 0<=f.GetDistanceToPoint(x,y,z)<=TOL]
                    _require(matches,'Не подтверждены стенки или толщина тройника.',role)
                    rim = [f.Reference for f in caps[side] if 0<=f.GetDistanceToPoint(x,y,z)<=TOL]
                    _require(rim,'Кромка не доходит до плоскости среза тройника.',role)
                    unused.difference_update(rim)
            _require(len(matches)==1,'Неоднозначная стенка тройника.',role)
            walls.remove(matches[0])
    _require(not walls and not unused,'Лишние грани звена тройника.',role)


def _branch_caps(pose,ends,groups,role):
    caps = {-1:[],1:[],0:groups[1]}
    for face in groups[-1]:
        normal = _world_direction(pose,coords(face.GetNormal(.5,.5)))
        matches = [k for k in (-1,1) if math.dist(normal,tuple(k*d for d in ends[k][2]))<1e-6]
        _require(len(matches)==1,'Лишняя плоскость торца тройника.',role)
        caps[matches[0]].append(face)
    _require(all(caps.values()),'Отсутствует срез тройника.',role)
    return caps


def _ends(layout, member, pose, p):
    # Local Z increases through the stock. A 202 runs from cut to free end.
    ends = {}
    for i, j in enumerate(layout.joints):
        if member.role not in (j.first, j.second):
            continue
        direction = 1 if member.role == j.first else -1
        cosine = math.sumprod(j.normal, pose.z)
        side = 1 if direction*cosine > 0 else -1
        _require(abs(cosine) > 1e-9 and side not in ends, 'Противоречивые торцы.', member.role)
        ends[side] = (i, j.center, j.normal, direction)
    if len(ends)==1 and isinstance(p,StraightSection):
        other = next(iter(ends))
        side = -other
        axis = member.pose.z
        center = tuple(u+side*p.height_at(0.)*d for u,d in zip(ends[other][1],axis))
        ends[side] = (None,center,axis,side)
    elif len(ends) == 1:
        _require(-1 in ends, 'Положение свободного торца.', member.role)
        center = member.pose.point((0., 0., p.stock))
        axis = member.pose.z
        _require(math.dist(pose.point((0., 0., p.stock)), center) <= TOL,
                 'Положение свободного торца.', member.role)
        ends[1] = (None, center, axis, 1)
    _require(set(ends) == {-1, 1}, 'Не подтверждены оба торца.', member.role)
    return ends


def _plane(face, pose, end, radius, role):
    _, center, n, sign = end
    point = pose.point(coords(face.GetPoint(.5, .5)))
    outward = _world_direction(pose, coords(face.GetNormal(.5, .5)))
    normal = tuple(sign*x for x in outward)
    cosine = math.sumprod(normal, n)
    _require(cosine > 0 and math.dist(normal, n) < 1e-6, 'Неверная нормаль среза.', role)
    # Bound the signed distance over the complete projected disk, including
    # the raised seam. The point returned by GetPoint need not lie inside the trim.
    distance = math.sumprod(normal, _difference(point, center))/cosine
    spread = radius*math.dist(normal, n)/cosine
    classify(0., False, abs(distance)+spread)
    return distance-spread, distance+spread


def _local_z(pose, end, x, y):
    _, center, normal, _ = end
    return math.sumprod(normal, _difference(center, pose.point((x, y, 0.)))) / math.sumprod(normal, pose.z)


def _profile(pose, ends, p, walls, caps, role):
    for arc in p.profile():
        for depth in (0., p.thickness):
            radius = arc['radius']-depth
            matches = [face for face in walls if abs(face.Radius-radius) <= TOL]
            for fraction in (.5, 0., 1., .25, .75):
                t = math.radians(arc['start_deg']+fraction*arc['sweep_deg'])
                x = arc['center'][0]+radius*math.cos(t)
                y = arc['center'][1]+radius*math.sin(t)
                lo, hi = (_local_z(pose, ends[i], x, y) for i in (-1, 1))
                _require(lo < hi, 'Торцы пересекаются на профиле.', role)
                for z in ((lo+hi)/2, lo, hi):
                    matches = [f for f in matches if 0 <= f.GetDistanceToPoint(x, y, z) <= TOL]
                    _require(matches, 'Не подтверждены поверхность, нахлёст или толщина.', role)
                if fraction == .5:
                    for side, z in ((-1, lo), (1, hi)):
                        _require(any(0 <= f.GetDistanceToPoint(x, y, z) <= TOL for f in caps[side]),
                                 'Кромка не доходит до плоскости торца.', role)
            _require(len(matches) == 1, 'Неоднозначная стенка.', role)
            walls.remove(matches[0])
    _require(not walls, 'Лишняя стенка.', role)


def _straight_profile(pose,ends,p,walls,sides,caps,role):
    """Resolve each cylindrical bend, flat wall and longitudinal sheet edge once."""
    profile = p.profile()
    planes = [(face,coords(face.GetNormal(.5,.5))) for face in sides]
    bends = [(face,face.Radius) for face in walls]

    def trace(points, normal=None, radius=None):
        if normal is not None:
            matches = [f for f,n in planes if math.dist(n,normal)<1e-6]
        else:
            matches = [f for f,r in bends if abs(radius-r)<=TOL]
        for i,(x,y) in enumerate(points):
            lo,hi = (_local_z(pose,ends[k],x,y) for k in (-1,1))
            _require(lo<hi,'Торцы пересекаются на профиле.',role)
            # A hole wholly inside the wall may remove material halfway
            # along it. Test the two rims, which must both remain intact.
            for side,z in ((-1,lo),(1,hi)):
                matches = [f for f in matches if 0<=f.GetDistanceToPoint(x,y,z)<=TOL]
                _require(matches,'Не подтверждены стенка, толщина или край полки.',role)
                if not i:
                    _require(any(0<=f.GetDistanceToPoint(x,y,z)<=TOL for f in caps[side]),
                             'Не подтверждена кромка на срезе.',role)
        _require(len(matches)==1,'Неоднозначная стенка.',role)
        group = planes if normal is not None else bends
        group[:] = [entry for entry in group if entry[0] is not matches[0]]

    for piece in profile:
        for depth in (0.,p.s):
            points = (piece.point(t,depth) for t in (.5,0.,1.,.25,.75))
            if piece.arc:
                trace(points,radius=piece.radius_at(depth))
            else:
                tx,ty = piece.tangent(.5)
                trace(points,normal=(-ty,tx,0.) if depth else (ty,-tx,0.))
    for piece,t,sign in ((profile[0],0.,-1),(profile[-1],1.,1)):
        normal = tuple(sign*v for v in piece.tangent(t))+(0.,)
        trace((piece.point(t,d) for d in (p.s/2,0.,p.s)),normal=normal)
    _require(not (planes or bends),'Лишняя стенка или край шва.',role)


def _conical_faces(view, part, role):
    """Separate end planes and foreign faces from the verified 216-style shell."""
    child = view.h.owner.source(role, Path(part.FileName))
    trim_id = child.record.features['cut']
    q = view.api.query
    faces = model_objects(view.api, q(part, 'IFeature7'), 6, 'IFace')
    if not faces:
        raise KitError('UNVERIFIED_JOINT', 'Нет граней конического звена.', role)
    body = q(faces[0].Body, 'IBody7')
    if not body.IsSolid:
        raise KitError('UNVERIFIED_JOINT', 'Нет твёрдого тела звена.', role)
    planes, other = [], []
    walls = 0
    found_trim = False
    for face in faces:
        if q(face.Body, 'IBody7').Reference != body.Reference:
            raise KitError('UNVERIFIED_JOINT', 'Лишнее тело звена.', role)
        owner = q(q(face, 'IModelObject').Owner, 'IModelObject')
        kind = owner.ModelObjectType
        if kind == 545:
            if face.IsCone:
                walls += 1
        elif kind == 26 and face.IsPlanar:
            planes.append(face)
        # A shallow sheet cut can notch a cap without splitting its face.
        # Compare IDs in the external part, not in the assembly's top part.
        elif kind == 78 and trim_id and view.ids.GetObjectId(owner, part) == trim_id:
            found_trim = True
        else:
            other.append(face)
    if not found_trim or walls != 8:
        raise KitError('UNVERIFIED_JOINT', 'Не подтверждены стенки или подрезка нахлёста звена.', role)
    return planes, other


def _interior_cut(api, face, nz):
    # A sheet hole (77) or cut (78) removes material. Type 26 is also
    # used by our end trims, so retain their planar faces for _plane.
    owner = api.query(api.query(face, 'IModelObject').Owner, 'IModelObject')
    return owner.ModelObjectType in (77, 78) or (
        owner.ModelObjectType == 26 and (not face.IsPlanar or abs(nz) < 1e-10))


def _section(api, part, member, layout, pose):
    role = member.role
    p = application_catalog().get(member.key).prepare(dict(member.inputs)).geometry
    branch = member.key in ('cylinder.04','tee.02.leg')
    ends = _branch_ends(layout,member,pose) if branch else _ends(layout, member, pose, p)
    feat = api.query(part, 'IFeature7')
    faces = model_objects(api, feat, 6, 'IFace')
    body = api.query(faces[0].Body, 'IBody7')
    _require(body.IsSolid, 'Нет твёрдого тела.', role)
    walls, sides, caps = [], [], {-1: [], 1: []}
    cuts = []
    for f in faces:
        _require(api.query(f.Body, 'IBody7').Reference == body.Reference, 'Разные тела.', role)
        nz = coords(f.GetNormal(.5, .5))[2]
        if _interior_cut(api, f, nz):
            cuts.append(f)
        elif f.IsCylinder:
            # Two independent radial normals determine the axis of an analytical cylinder.
            a, b = (coords(f.GetNormal(t, .5)) for t in (.25, 1.25))
            _require(abs(a[2])+abs(b[2]) < 1e-10 and abs(math.sumprod(a, b)) < .999999,
                     'Неверная ось цилиндра.', role)
            walls.append(f)
        elif f.IsPlanar:
            if abs(nz) < 1e-10:
                sides.append(f)
            else:
                caps[1 if nz > 0 else -1].append(f)
        else:
            raise KitError('UNVERIFIED_JOINT', 'Неизвестная поверхность тела.', role)
    straight = isinstance(p,StraightSection)
    count = len(p.profile()) if straight else 4
    bends = sum(piece.arc for piece in p.profile()) if straight else 4
    _require(len(walls)==2*bends and len(sides)==2*(count-bends)+2
             and len(caps[1])==count and (branch or len(caps[-1])==count),
             'Не подтверждены стенки, шов и торцы обечайки.', role)
    _require(not any(f.IsConnectedWith(cap) for f in cuts for group in caps.values() for cap in group),
             'Сторонний вырез затрагивает кромку торца.', role)
    if branch:
        caps = _branch_caps(pose,ends,caps,role)
    # Interior subtractions cannot extend the shell past either cap.
    result = {}
    radius = math.hypot(p.A/2+p.s,p.B/2) if straight else p.diameter/2+p.thickness
    for side, end in ends.items():
        i, center, normal, _ = end
        limit = radius/abs(math.sumprod(normal, pose.z))+TOL
        ranges = [_plane(f, pose, end, limit, role) for f in caps[side]]
        origin = pose.point((0., 0., _local_z(pose, end, 0., 0.)))
        _require(math.dist(center, origin) <= TOL, 'Ось не проходит через центр торца.', role)
        if i is not None:
            result[i] = (min(v[0] for v in ranges), max(v[1] for v in ranges))
    if straight:
        _straight_profile(pose,ends,p,walls,sides,caps,role)
        return result,(p.A/2,p.B/2,p.Rv,p.s,getattr(p,'n',4))
    if branch:
        _branch_profile(pose,ends,p,walls,caps,role)
    else:
        _profile(pose, ends, p, walls, caps, role)
    return result, (p.diameter/2, p.diameter/2-p.thickness)


def _match_section(joint,a,b,r1,r2):
    n = joint.normal
    def reflect(axis):
        return tuple(v-2*math.sumprod(n,axis)*w for v,w in zip(axis,n))
    direction = min(abs(math.sumprod(n,v)) for v in (a.z,b.z))
    _require(len(r1)==len(r2) and direction>1e-9,'Разные сечения стыка.',joint.first)
    plane = (None,joint.center,n,1)
    def intercept(pose,x,y):
        return pose.point((x,y,_local_z(pose,plane,x,y)))

    # Each origin may independently be within tolerance of its target.
    # Only relative displacements in the common plane bound a mismatch.
    mismatch = math.dist(intercept(a,0.,0.),intercept(b,0.,0.))
    if len(r1)==2:
        # Round members may rotate their seams and reverse their extrusion.
        error = min(math.dist(reflect(a.z),y) for y in (b.z,tuple(-v for v in b.z)))
        scale = max(r1)/direction
    else:
        # The seam wall, the transverse axis and the projected perimeter
        # must all agree after reflection in the mitre plane.
        error = max(math.dist(reflect(x),y) for x,y in (
            (a.x,b.x),(a.y,b.y),(a.z,tuple(-v for v in b.z))))
        scale = math.hypot(r1[0]+r1[3],r1[1])/direction
        # The projection is affine. Its largest difference over the
        # bounding rectangle occurs at a corner, including the lip.
        mismatch = max(mismatch,*(math.dist(intercept(a,x,y),intercept(b,x,y))
                                   for x in (-r1[0],r1[0]+r1[3]) for y in (-r1[1],r1[1])))
    envelope_error = mismatch+error*scale if len(r1)==2 else max(mismatch,error*scale)
    _require(envelope_error + max(abs(u-v) for u,v in zip(r1,r2)) <= TOL,
             'Не совпали номинальные контуры стыка.', joint.first)


def verify_joints(h: Handle, layout: Layout) -> tuple[str, ...]:
    view = _Assembly(h)
    stored = read_envelope(h.document)
    pending = h.owner.pending_placement
    if pending and pending[0] is h and stored == pending[2]:
        _, path, _, root = pending
    else:
        path, root = h.expected_path, stored
    _require(path and isinstance(root, Root) and root.key == layout.key, 'Нет проверенной сборки.')
    actual = view.read(root, path)
    _positions(layout, actual)
    links = {link.role: link for link in root.links}
    _require(links.keys() == {m.role for m in layout.members}, 'Изменился состав сборки.')
    if layout.key in ('tee.03','tee.04','tee.05'):
        if layout.key=='tee.03':
            from razvertka.elements.tee_03.joint import verify_assembly
        elif layout.key=='tee.04':
            from razvertka.elements.tee_04.joint import verify_assembly
        else:
            from razvertka.elements.tee_05.joint import verify_assembly
        parts = {k:view.find(link, Path(actual[k].file)) for k,link in links.items()}
        verify_assembly(view.api if layout.key=='tee.03' else view,parts,layout,actual)
        warnings = ()
    elif layout.key=='elbow.04':
        from razvertka.elements.elbow_04.joint import verify_assembly
        parts = {k:view.find(link, Path(actual[k].file)) for k,link in links.items()}
        warnings = verify_assembly(view,parts,layout,actual)
    else:
        warnings = _planar_joints(view, layout, actual, root, links)
    _require(read_envelope(h.document) == stored and view.read(root, path) == actual,
             'Состав или положение изменились при проверке.')
    return tuple(warnings)


def _planar_joints(view, layout, actual, root, links):
    sections = {}
    for m in layout.members:
        part = view.find(links[m.role], Path(actual[m.role].file))
        sections[m.role] = _section(view.api, part, m, layout, actual[m.role].pose)
    warnings = []
    labels = element_for(root.key, root.algorithm).suffixes(layout.inputs)
    for i, joint in enumerate(layout.joints):
        a, b = joint.first, joint.second
        first, r1 = sections[a]
        second, r2 = sections[b]
        error = _separation(first[i], second[i])
        _match_section(joint,actual[a].pose,actual[b].pose,r1,r2)
        reference = 'от касательной в XY к +Z'
        if layout.key=='tee.02':
            across = next(m.role for m in layout.members if m.role not in (a,b))
            reference = f'от касательной к оси звена {across[-1]}'
        for inner, side in ((False, 'снаружи'), (True, 'изнутри')):
            for step in seam_steps(layout, joint, inner=inner):
                if classify(step.height, False, error) == 'STEP':
                    location = (f'от {step.start:.4f} до {step.end:.4f} мм по Z'
                                if len(r1)>2 else
                                f'{step.start:.3f}°–{step.end:.3f}° {reference}')
                    warnings.append(f'Стык {i+1}, {labels[step.role]}. '
                                    f'Неперекрытый выступ {side} до {step.height:.4f} мм, {location}.')
    return warnings
