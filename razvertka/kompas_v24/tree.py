"""Identify sheet operations, preserve user features and surface native API7 errors."""
from collections import Counter
from dataclasses import dataclass, replace

from razvertka.kompas_v24 import storage
from razvertka.record import Record
from ruled_lap_v24 import WindowsCom


SHELL_TYPES = dict(profile=5, shell=545)
RUN_TYPES = dict(SHELL_TYPES, boreTilt=15, borePlane=14, boreSketch=5, boreCut=26)
TAP_TYPES = dict(SHELL_TYPES, boreTilt=15, boreSketch=5, boreCut=26)
SECTION_TYPES = dict(SHELL_TYPES, baseSketch=5, baseCut=26, topSketch=5, topCut=26)
OBLIQUE_TYPES = dict(SHELL_TYPES, slopeSketch=5, slopeCut=26)
RIDGE_TYPES = dict(SHELL_TYPES, ridgeSketch=5, ridgeCut=26)
DOUBLE_TYPES = dict(OBLIQUE_TYPES, lowerPlane=15, lowerSketch=5, lowerCut=26)
INCLINED_TYPES = dict(axisPlane=15, **SHELL_TYPES, baseSketch=5, baseCut=26, topSketch=5, topCut=26)
TYPES = dict(SHELL_TYPES, unbend=536, trimSketch=5, cut=78, rebend=537)
APEX_TYPES = dict(TYPES, tipSketch=5, tip=28)
CONE_SECTION_TYPES = dict(TYPES, sectionPlane=15, sectionSketch=5, sectionCut=26)
TILTED_CONE_TYPES = dict(CONE_SECTION_TYPES, lowerSketch=5, lowerCut=26)
ECCENTRIC_TYPES = dict(profile=5, upperPlane=14, upperProfile=5, shell=606,
                       unbend=536, trimSketch=5, cut=78, rebend=537)
ECCENTRIC_SEGMENTS = 48
DEFAULTS = (1, 2, 3, 4, 71, 72, 73)
TOPOLOGY = (6, 7, 8)
BEND, UNFOLD = 540, 538


class GuardError(RuntimeError):
    def __init__(self, code, reason):
        self.code = code
        self.reason = reason
        super().__init__(self.reason)


ROLE_NAMES = dict(profile="профиль обечайки", shell="обечайка", unbend="разгибание",
                  upperPlane="плоскость верхнего торца", upperProfile="профиль верхнего торца",
                  slopeSketch="эскиз косого среза", slopeCut="косой срез",
                  ridgeSketch="эскиз левого и правого срезов", ridgeCut="левый и правый срезы",
                  lowerPlane="плоскость нижнего среза", lowerSketch="эскиз нижнего среза",
                  lowerCut="нижний срез",
                  axisPlane="плоскость нормального сечения",
                  boreTilt="наклон врезки", borePlane="плоскость отверстия",
                  boreSketch="окружность врезки", boreCut="цилиндрический вырез врезки",
                  baseSketch="эскиз нижнего среза", baseCut="нижний срез",
                  topSketch="эскиз верхнего среза", topCut="верхний срез",
                  sectionPlane="плоскость среза конуса", sectionSketch="эскиз среза конуса",
                  sectionCut="косой срез конуса",
                  tipSketch="сечение вершины", tip="вращение вершины",
                  trimSketch="эскиз подрезки", cut="вырез нахлёста", rebend="сгибание")


class MissingRole(GuardError):
    def __init__(self, role):
        self.role = role
        super().__init__("MISSING_ROLE", f"Не подтверждена операция «{ROLE_NAMES[role]}».")


@dataclass(frozen=True)
class Feature:
    reference: int
    kind: int
    name: str
    excluded: bool
    valid: bool
    error: int
    obj: object


@dataclass(frozen=True)
class TreeSnapshot:
    roles: dict
    types: dict
    parents: dict
    excluded: dict
    unfolded: bool
    node_counts: dict
    foreign: tuple
    sheet_nodes: tuple

    @property
    def issues(self):
        return tuple(x for x in self.foreign + self.sheet_nodes
                     if not x.excluded and (x.error or not x.valid))


def _require(ok, reason):
    if not ok:
        raise GuardError("UNVERIFIED_TREE", reason)


def _items(value):
    if value is None:
        return ()
    return value if isinstance(value, (list, tuple)) else (value,)


def _role_types(record):
    # Use the validated element schema, never the list of surviving COM links.
    for schema in (SHELL_TYPES, OBLIQUE_TYPES, DOUBLE_TYPES, RIDGE_TYPES, INCLINED_TYPES, SECTION_TYPES,
                   TYPES, APEX_TYPES, CONE_SECTION_TYPES, TILTED_CONE_TYPES, ECCENTRIC_TYPES,
                   RUN_TYPES, TAP_TYPES):
        if record.features.keys() == schema.keys():
            return schema
    raise GuardError("UNVERIFIED_TREE", "Неизвестная схема связей детали.")


def inspect_tree(doc, record: Record) -> TreeSnapshot:
    """Never infer ownership from names, order, visibility or the active tab."""
    return _guarded_inspect(doc, record, standalone=True)


def inspect_verified(doc, record: Record) -> TreeSnapshot:
    """For a caller that checks the containing envelope before and after inspection."""
    return _guarded_inspect(doc, record, standalone=False)


def _guarded_inspect(doc, record, *, standalone):
    try:
        _require(record is not None and (not standalone or storage.read_record(doc) == record),
                 "Запись детали отсутствует или изменилась.")
        return _inspect(doc, storage.resolve_roles(doc, record), record)
    except GuardError:
        raise
    except storage.MissingLink as exc:
        raise MissingRole(exc.role) from exc
    except storage.StorageError as exc:
        raise GuardError("UNVERIFIED_TREE", str(exc)) from exc
    except Exception as exc:
        raise GuardError("UNVERIFIED_TREE", "Не удалось проверить все связи дерева.") from exc


def _inspect(doc, roles, record):
    required = _role_types(record)
    q = WindowsCom().query
    part = q(doc, "IKompasDocument3D").TopPart
    params = q(part, "ISheetMetalContainer").SheetMetalBendUnfoldParameters
    flat = params.Unfold

    def model(obj):
        return q(obj, "IModelObject")

    def feature(obj):
        return q(obj, "IFeature7")

    def ref(obj):
        return model(obj).Reference

    roles = {key: model(obj) for key, obj in roles.items()}
    types = {key: obj.ModelObjectType for key, obj in roles.items()}
    ids = {key: obj.Reference for key, obj in roles.items()}
    for key, kind in required.items():
        if types.get(key) != kind:
            raise MissingRole(key)
    _require(types == required and len(set(ids.values())) == len(required),
             "Неверные типы или повторные ссылки на операции детали.")
    defaults = {kind: ref(part.DefaultObject(kind)) for kind in DEFAULTS}
    own = set(ids.values()) | set(defaults.values())
    _require(len(own) == len(DEFAULTS) + len(required) and all(own),
             "Не подтверждены базовые объекты детали.")

    objects = {}
    topology = {}

    def register(obj, *, geometry=False):
        mo = model(obj)
        key, kind = mo.Reference, mo.ModelObjectType
        _require(key and kind, "Отсутствует идентификатор или тип узла.")
        if geometry and kind in TOPOLOGY:
            topology[key] = (kind, mo)
        else:
            if key in objects:
                _require(objects[key][0] == kind, "Противоречивые типы объекта.")
            objects[key] = (kind, mo)
        return key

    for obj in _items(q(part, "IModelContainer").Objects(0)):
        register(obj, geometry=True)
    inventory = set(objects)
    order = list(dict.fromkeys(register(obj) for obj in
                               _items(feature(part).SubFeatures(0, True, True))))
    root = set(order)

    # Walk nested, suppressed and dependency-only nodes once per document reference.
    nested, parents, children, excluded = {}, {}, {}, {}
    pending = list(objects)
    features = {}
    while pending:
        key = pending.pop()
        if key in nested:
            continue
        kind, obj = objects[key]
        f = feature(obj)
        links = q(obj, "IModelObject1")
        nested[key] = {register(x) for x in _items(f.SubFeatures(0, True, True))}
        parents[key] = {register(x) for x in _items(links.Parents(1))}
        children[key] = {register(x) for x in _items(links.Childrens(1))}
        pending.extend((nested[key] | parents[key] | children[key]) - nested.keys())
        excluded[key] = f.Excluded
        if key not in own:
            features[key] = Feature(key, kind, obj.Name, f.Excluded, f.Valid, f.ObjectError, obj)
        else:
            _require(obj.Part.Reference == part.Reference and f.Valid and not f.IsRollBacked
                     and not f.Excluded and not f.ObjectError,
                     "Не подтверждена собственная операция или система координат.")

    origin, shell = defaults[4], ids["shell"]
    bends = {k for k in nested[shell] if objects[k][0] == BEND}
    unfolds = {k for k in root if objects[k][0] == UNFOLD}
    state_ok = not flat if "tip" in required else params.IsCreated
    transition = required is ECCENTRIC_TYPES and record.element in ('transition.01','transition.03')
    bend_count = 5 if required is ECCENTRIC_TYPES else 4
    if transition:
        bend_count = 17
    if required is SECTION_TYPES:
        if record.element == "shaped.polygon":
            from razvertka.elements.shaped_polygon.geometry import count
            # On a change of n we still have the previous stored dimensions.
            # Check the measured corner count independently of those values.
            bend_count = count(len(bends)-2)+2
        elif record.element == "shaped.flatoval":
            bend_count = 4
        else:
            _require(record.element == "shaped.rect", "Неизвестное сечение патрубка.")
            bend_count = 6
    _require(len(bends) == bend_count and len(unfolds) == int(flat) and state_ok,
             "Не подтверждены сгибы или состояние развёртки.")
    _require(own <= inventory and {origin, *ids.values()} <= root and
             all(objects[k][0] == t for t, k in defaults.items()) and
             set(defaults.values()) - {origin} <= nested[origin],
             "Отсутствуют обязательные узлы детали.")
    _require([k for k in order if k in ids.values()] == [ids[name] for name in required],
             "Нарушен порядок собственных операций детали.")
    sheet = bends | unfolds
    foreign = tuple(node for k, node in features.items() if k not in sheet)
    sheet_nodes = tuple(node for k, node in features.items() if k in sheet)

    expected = {ids["profile"]: {origin, defaults[1]}, shell: {ids["profile"]}}
    if "axisPlane" in ids:
        expected[ids["axisPlane"]] = {defaults[1], defaults[72]}
        expected[ids["profile"]] = {origin, ids["axisPlane"]}
    sketches = {"profile": (4, 12)}
    if "boreCut" in ids:
        expected[ids["boreTilt"]] = {defaults[1], defaults[72]}
        if "borePlane" in ids:
            expected[ids["borePlane"]] = {ids["boreTilt"]}
        expected[ids["boreSketch"]] = {origin, ids.get("borePlane", ids["boreTilt"])}
        expected[ids["boreCut"]] = {ids["boreSketch"]}
        sketches["boreSketch"] = (1, 3)
        cutter = q(roles["boreCut"], "ICutExtrusion")
        _require(ref(cutter.Sketch) == ids["boreSketch"] and cutter.Cut and cutter.Direction == 2,
                 "Изменены эскиз или направление выреза врезки.")
    if required is SECTION_TYPES:
        sketches["profile"] = (2*bend_count, 5*bend_count)
    if "tip" in required:
        expected[ids["tipSketch"]] = {origin, defaults[2]}
        expected[ids["tip"]] = {ids["tipSketch"], defaults[73]}
        sketches["tipSketch"] = (4, 8)
        tip = q(roles["tip"], "IRotated")
        _require(ref(tip.Profile) == ids["tipSketch"] and ref(tip.Axis) == defaults[73]
                 and abs(tip.Angle(True)-360) < 1e-8, "Изменено вращение вершины.")
    for plane_role in ("lowerPlane", "sectionPlane"):
        if plane_role in required:
            expected[ids[plane_role]] = {defaults[2], defaults[73]}
    for prefix in ("slope", "lower", "ridge", "base", "top", "section"):
        sketch, cut = prefix+"Sketch", prefix+"Cut"
        if cut not in required:
            continue
        plane = ids.get(prefix+"Plane", defaults[2])
        if required is TILTED_CONE_TYPES and prefix == "lower":
            plane = ids["sectionPlane"]
        expected.update({ids[sketch]: {origin, plane}, ids[cut]: {ids[sketch]}})
        ridge = (prefix == "ridge" or (prefix == "section" and record.element == "cone.04")
                 or (prefix == "lower" and record.element == "tee.04.leg"))
        sketches[sketch] = (5, 10) if ridge else (4, 8)
        cutter = q(roles[cut], "ICutExtrusion")
        # Only 202 can also remove the complementary region. Its reader
        # verifies the corresponding closing edge below the entire stock.
        allow_waste = required is OBLIQUE_TYPES and record.element == "cylinder.02"
        _require(ref(cutter.Sketch) == ids[sketch] and (not cutter.Cut or allow_waste)
                 and cutter.Direction == 2,
                 "Изменён эскиз или направление косого среза.")
    if "cut" in required:
        expected.update({ids["trimSketch"]: {origin, shell}, ids["cut"]: {ids["trimSketch"]},
                         ids["unbend"]: {shell}, ids["rebend"]: {shell}})
        sketches["trimSketch"] = (6, 12)
    if required is ECCENTRIC_TYPES:
        expected[ids["upperPlane"]] = {defaults[1]}
        expected[ids["upperProfile"]] = {origin, ids["upperPlane"]}
        expected[shell].add(ids["upperProfile"])
        sketches["profile"] = sketches["upperProfile"] = (21, 59) if transition else (5, 15)
        n = ECCENTRIC_SEGMENTS + 3
        sketches["trimSketch"] = (n, 2*n)
        loft = q(roles["shell"], "ISheetMetalLinearRuledShell")
        _require(ref(loft.Sketch2) == ids["upperProfile"], "Изменён второй профиль обечайки.")
    expected.update({k: {shell} for k in bends | unfolds})
    for key, sources in expected.items():
        _require(parents[key] == sources and all(key in children[p] for p in sources),
                 "Нарушена зависимость между операциями детали.")

    body = q(roles["shell"], "ISheetMetalBody")
    bodies = _items(feature(roles["shell"]).ResultBodies)
    _require(ref(body.Sketch) == ids["profile"] and len(bodies) == 1,
             "Не подтверждены эскиз или тело обечайки.")
    if "cut" in required:
        cut = q(roles["cut"], "ISheetMetalCut")
        _require(ref(cut.Sketch) == ids["trimSketch"] and ref(bodies[0]) == ref(cut.Body),
                 "Не подтверждены эскиз или тело подрезки.")

    counts = Counter()
    for kind, obj in topology.values():
        counts[ref(obj.Owner), kind] += 1
    for name, (edges, vertices) in sketches.items():
        key = ids[name]
        _require([counts[key, i] for i in TOPOLOGY] == [0, edges, vertices],
                 "Изменён состав геометрии собственного эскиза.")

    names = {v: k for k, v in ids.items()}
    names.update({v: f"default:{k}" for k, v in defaults.items()})
    links = {k: tuple(sorted(names[x] for x in parents[v])) for k, v in ids.items()}
    kinds = Counter(kind for kind, _ in objects.values())
    kinds.update(kind for kind, _ in topology.values())
    return TreeSnapshot(roles, types, links, {k: excluded[v] for k, v in ids.items()},
                        flat, dict(kinds), foreign, sheet_nodes)


def highlight_issues(doc, snapshot):
    """KOMPAS owns the error badges. Some native warnings only set ObjectError."""
    if not snapshot.issues:
        return
    manager = WindowsCom().query(doc, "IKompasDocument3D").SelectionManager
    for issue in snapshot.issues:
        manager.Select(issue.obj)


@dataclass(frozen=True)
class MemberRebuild:
    """Give existing builders a document and an explicit, checked source for its record."""
    handle: object
    check_record: object

    @property
    def document(self):
        return self.handle.document

    def assert_current(self):
        self.handle.assert_current()


def rebuild_and_inspect(session, record):
    """Recalculate after the caller has applied validated element parameters."""
    session.assert_current()
    doc = session.document
    native = WindowsCom().query(doc, "IKompasDocument3D")
    rebuilt = native.RebuildDocument()
    session.assert_current()
    if isinstance(session, MemberRebuild):
        session.check_record(record)
        snapshot = inspect_verified(doc, record)
        session.check_record(record)
    else:
        snapshot = inspect_tree(doc, record)
    _require(rebuilt or any(x in snapshot.foreign for x in snapshot.issues),
             "КОМПАС не подтвердил перестроение документа.")
    session.assert_current()
    highlight_issues(doc, snapshot)
    return snapshot


def anchor_repair(doc, candidate, query):
    snapshot_profile(storage.resolve_roles(doc, candidate)["profile"], query)


def snapshot_profile(profile, query):
    # On v24 neither AddVariable nor Note alone creates an undo step.
    # Closing the unchanged profile records a full model snapshot (V07).
    sketch = query(profile, "ISketch")
    if sketch.BeginEdit() is None or not sketch.EndEdit():
        raise RuntimeError("Не удалось зафиксировать состояние эскиза для отмены и повтора.")


def repair_link(session, record, role, confirm):
    """Validate a manual selection twice. Only explicit confirmation changes metadata."""
    doc = session.document
    q = WindowsCom().query
    native = q(doc, "IKompasDocument3D")
    required = _role_types(record)

    def proposed():
        session.assert_current()
        _require(storage.read_record(doc) == record, "Запись изменилась. Повторите команду.")
        selected = _items(native.SelectionManager.SelectedObjects)
        _require(len(selected) == 1, "Выберите ровно одну операцию в дереве детали.")
        obj = q(selected[0], "IModelObject")
        _require(obj.Part.Reference == native.TopPart.Reference and
                 role in required and obj.ModelObjectType == required[role],
                 "Не подходит тип операции или её владелец.")
        features = dict(record.features)
        features.update(storage.feature_ids(doc, {role: obj}))
        _require(len(set(features.values())) == len(required), "Эта операция уже связана с другой ролью.")
        updated = replace(record, revision=record.revision + 1, features=features)
        snapshot = _inspect(doc, storage.resolve_roles(doc, updated), updated)
        _require(snapshot.roles[role].Reference == obj.Reference,
                 "Не удалось подтвердить выбранную операцию.")
        return updated, obj.Reference, obj.Name

    first = proposed()
    if not confirm(f"Связать «{ROLE_NAMES[role]}» с «{first[2]}»?\n"
                   "Изменится только запись плагина в открытой детали."):
        return None
    _require(proposed() == first, "Выбор изменился. Повторите команду.")
    session.assert_current()
    from razvertka.kompas_v24.update import repair_record
    repair_record(session, record, first[0])
    return first[0]
