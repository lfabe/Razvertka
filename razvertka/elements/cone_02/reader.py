"""V05. Read live cone dimensions in the input basis without editing the part."""
from contextlib import contextmanager
from dataclasses import dataclass
import math
import sys
from pathlib import Path
from typing import Optional
from uuid import uuid4

from geometry import Parameters
from razvertka.kompas_v24 import storage
from razvertka.kompas_v24.tree import TreeSnapshot, inspect_tree
from razvertka.record import Record
from ruled_lap_v24 import WindowsCom, coords, edges, model_objects, seam_points


TOL = .001
if getattr(sys, "frozen", False):
    from razvertka.standalone import data_dir
    RUNS = data_dir() / "temp"
else:
    RUNS = Path(__file__).resolve().parents[3] / "build" / "stage1" / "runs"


class MeasurementError(ValueError):
    pass


def _require(ok, reason):
    if not ok:
        raise MeasurementError(reason)


@dataclass(frozen=True)
class Shell:
    radius: float
    height: float
    thickness: float
    draft: float  # API7 returns degrees.
    origin: float = 0.  # Angle of the free end of the main arc about the cone axis.

    @property
    def slope(self):
        return math.tan(math.radians(self.draft))

    def radius_at(self, z):
        return self.radius - z * self.slope

    def dimensions(self, basis):
        shift = 2 * self.thickness * math.hypot(1, self.slope) if basis == "inner" else 0.
        return 2 * self.radius - shift, 2 * self.radius_at(self.height) - shift


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    d: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and all(v is not None for v in (self.D, self.d, self.H, self.s, self.L))


def _body_parameters(tree, values):
    """Keep each usable dimension even if the next API call fails."""
    q = WindowsCom().query
    body = q(tree.roles["shell"], "ISheetMetalBody")
    _require(body.Direction == 0 and body.ThicknessDirection,
             "Изменено направление построения обечайки.")
    for field, read in (("H", lambda: body.Depth(True)), ("s", lambda: body.Thickness)):
        try:
            value = read()
            if math.isfinite(value) and value > 0:
                values[field] = value
        except Exception:
            # A COM failure on one property must not hide the other.
            values[field] = None
    _require(values.get("H") and values.get("s"), "Не подтверждены глубина или толщина обечайки.")
    ruled = q(tree.roles["shell"], "ISheetMetalRuledShell")
    _require(ruled.DraftOutward(True) and not ruled.KeepRadius,
             "Изменено направление уклона обечайки.")
    angle = ruled.DraftValue(True)
    _require(math.isfinite(angle) and 0 < angle < 90, "Не подтверждён уклон обечайки.")
    return values["H"], values["s"], angle


def _read_shell(tree, h, s, angle):
    com = WindowsCom()
    profile = com.query(tree.roles["profile"], "IFeature7")
    arcs = model_objects(com, profile, 7, "IEdge")
    _require(len(arcs) == 4 and all(e.IsSketchEdge and e.IsArc for e in arcs),
             "Не подтверждены четыре дуги профиля.")
    main = [e for e in arcs if e.GetLength(1) > math.pi * e.MathCurve.Radius]
    _require(len(main) == 1, "Не найдена единственная основная дуга профиля.")
    arc = main[0]
    _require(math.hypot(*coords(arc.MathCurve.GetCentre())) <= TOL,
             "Центр профиля смещён относительно оси конуса.")
    others = [coords(e.GetPoint(end)) for e in arcs if e is not arc for end in (True, False)]
    ends = [coords(arc.GetPoint(end)) for end in (True, False)]
    free = [p for p in ends if all(math.dist(p, other) > TOL for other in others)]
    _require(len(free) == 1, "Не удалось определить начало нахлёста.")
    x, y, _ = free[0]
    shell = Shell(arc.MathCurve.Radius, h, s, angle, math.atan2(y, x))
    _require(shell.radius_at(h) > 0, "Неверный радиус малого торца.")
    return shell


def _surface_reader(tree):
    com = WindowsCom()
    shell = com.query(tree.roles["shell"], "IFeature7")
    cut = tree.roles["cut"].Reference

    def read(params):
        walls, lips = [], []
        for face in model_objects(com, shell, 6, "IFace"):
            if not face.IsCone:
                continue
            boundary = edges(com, face)
            normal_z = coords(face.GetNormal(.5, .5))[2]
            if normal_z > 0:
                # Both long circular rims belong to the main outside wall.
                rims = set()
                for edge in boundary:
                    if not edge.IsArc:
                        continue
                    curve = edge.MathCurve
                    x, y, z = coords(curve.GetCentre())
                    if math.hypot(x, y) > TOL or edge.GetLength(1) <= math.pi * curve.Radius:
                        continue
                    for end in (0., params.height):
                        if abs(z-end) <= TOL and abs(curve.Radius-params.radius_at(end)) <= TOL:
                            rims.add(end)
                if len(rims) == 2:
                    walls.append(face)
            else:
                # Only the through-thickness cut can own the actual trimmed edge.
                curves = [e.MathCurve for e in boundary if not e.IsArc and not e.IsStraight
                          and com.query(e.Owner, "IModelObject").Reference == cut]
                if curves:
                    lips.append((face, curves))
        _require(len(walls) == 1, "Не подтверждены радиусы основной поверхности на обоих торцах.")
        return walls[0], lips
    return read


def _fingerprint(tree):
    """Compare live sketch coordinates, including the interior of trimmed curves."""
    com = WindowsCom()
    result = []
    for role in ("profile", "trimSketch", "sectionSketch", "lowerSketch"):
        if role in ("sectionSketch", "lowerSketch") and role not in tree.roles:
            continue
        feature = com.query(tree.roles[role], "IFeature7")
        sketch_edges = model_objects(com, feature, 7, "IEdge")
        _require(sketch_edges, "Не удалось сверить геометрию эскиза.")
        for edge in sketch_edges:
            curve = edge.MathCurve
            a, b = curve.ParamMin, curve.ParamMax
            points = tuple(tuple(round(v, 7) for v in coords(curve.GetPoint(a+(b-a)*i/8)))
                           for i in range(9))
            result.append((role, min(points, points[::-1])))
    return _read_shell(tree, *_body_parameters(tree, {})), sorted(result)


@contextmanager
def _folded(doc, tree, record, reader=None, fingerprint=None):
    fingerprint = fingerprint or _fingerprint
    reader = reader or _surface_reader
    if not tree.unfolded:
        yield reader(tree)
        return
    q = WindowsCom().query
    part = q(doc, "IKompasDocument3D").TopPart
    app = doc.Application
    docs = app.Documents
    original = doc.Reference, doc.PathName, doc.Changed
    _require(app.ActiveDocument.Reference == doc.Reference, "Сменилась активная деталь.")
    before = fingerprint(tree)
    RUNS.mkdir(parents=True, exist_ok=True)
    # KOMPAS can keep the containing directory open even after Close(0).
    path = RUNS / f"V05-{uuid4().hex}.m3d"
    try:
        _require(part.SaveAs(str(path)) and path.is_file(), "Не получена копия текущей детали.")
        copy = docs.Open(str(path), False, False)
        _require(copy is not None and copy.Reference != doc.Reference and
                 Path(copy.PathName).resolve() == path, "Не подтверждена изолированная копия.")
        try:
            _require(not copy.Visible, "Не подтверждён скрытый режим копии.")
            clone = inspect_tree(copy, record)
            _require(clone.unfolded and before == fingerprint(clone),
                     "Копия не совпала с текущими эскизами и параметрами.")
            top = q(copy, "IKompasDocument3D").TopPart
            params = q(top, "ISheetMetalContainer").SheetMetalBendUnfoldParameters
            params.Unfold = False
            _require(not params.Unfold, "Не удалось свернуть контрольную копию.")
            folded = inspect_tree(copy, record)
            _require(not folded.unfolded and before == fingerprint(folded),
                     "После сгибания копии изменились эскизы или параметры конуса.")
            yield reader(folded)
        finally:
            copy.Close(0)
            _require(original == (doc.Reference, doc.PathName, doc.Changed) and
                     app.ActiveDocument.Reference == doc.Reference and
                     storage.read_record(doc) == record and
                     q(part, "ISheetMetalContainer").SheetMetalBendUnfoldParameters.Unfold and
                     fingerprint(tree) == before, "Изменилось состояние исходной детали.")
    finally:
        path.unlink(missing_ok=True)


def _lap(shell, wall, lips):
    _require(len(lips) == 1, "Не определена единственная контактная кромка выреза.")
    lip, curves = lips[0]
    widths, spans = [], []
    for curve in curves:
        points = seam_points(curve, shell.height)
        if not points:
            continue
        heights = []
        for x, y, z in points:
            r = shell.radius_at(z)
            _require(abs(math.hypot(x, y)-r) <= TOL, "Кромка вышла за радиус контакта.")
            angle = math.remainder(math.atan2(y, x) - shell.origin, 2*math.pi)
            heights.append(z)
            widths.append(r*angle)
        spans.append((min(heights), max(heights)))
    at = 0.
    for lo, hi in sorted(spans):
        _require(abs(lo-at) <= TOL, "Кромка нахлёста прерывается по высоте.")
        at = hi
    _require(widths and abs(at-shell.height) <= TOL, "Кромка не охватывает всю высоту.")
    low, high = min(widths), max(widths)
    _require(low > 0 and high-low <= TOL,
             f"Непостоянный нахлёст {low:.4f}…{high:.4f} мм.")
    width = (low + high)/2
    for i in range(41):
        z = shell.height*i/40
        r = shell.radius_at(z)
        for fraction in (.01, .5, .99):
            angle = shell.origin + fraction*width/r
            point = r*math.cos(angle), r*math.sin(angle), z
            _require(all(0 <= f.GetDistanceToPoint(*point) <= TOL for f in (wall, lip)),
                     "Не подтверждён контакт поверхностей нахлёста.")
    return width


def measure_cone(doc, tree: TreeSnapshot, record: Record) -> Measurement:
    basis = record.input["basis"]
    saved = {k: record.input[k] for k in ("D", "d", "H", "s")}
    saved["L"] = record.seam["width"]
    values = dict.fromkeys(saved)
    errors = {}
    try:
        shell = _read_shell(tree, *_body_parameters(tree, values))
        with _folded(doc, tree, record) as read:
            wall, lips = read(shell)
            values["D"], values["d"] = shell.dimensions(basis)
            values["L"] = _lap(shell, wall, lips)
        Parameters.for_cone(values["D"], values["d"], values["H"], values["s"], values["L"],
                            inner=basis == "inner")
    except Exception as exc:
        reason = str(exc) or "Не удалось прочитать геометрию."
        errors = {k: reason for k, v in values.items() if v is None} or {"model": reason}
    changes = {k: (saved[k], v) for k, v in values.items()
               if v is not None and abs(v-saved[k]) > TOL}
    return Measurement(**values, basis=basis, unfolded=tree.unfolded, changes=changes, errors=errors)
