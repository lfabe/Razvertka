"""V03 disposable cones and V04 tree diagnostics."""
from hashlib import sha256
import json
import math
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from geometry import Parameters, shell_profile
from razvertka.kompas_v24 import storage
from razvertka.kompas_v24.tree import TYPES
from razvertka.record import Record, RecordError, encode
from ruled_lap_v24 import WindowsCom, build


CASES = {
    "A": ("outer", 300, 80, 400, 2, 6),
    "B": ("outer", 500, 120, 600, 1.5, 12),
    "C": ("inner", 200, 80, 80, 2.4, 6),
}
NEGATIVE_MARKER = "Razvertka.V03"


def tree_report(snapshot):
    """Keep COM objects and user-supplied names out of the diagnostic log."""
    def entries(nodes):
        return [dict(reference=f.reference, kind=f.kind, valid=f.valid,
                     excluded=f.excluded, error=f.error) for f in nodes]

    return dict(unfolded=snapshot.unfolded, types=snapshot.types, counts=snapshot.node_counts,
                parents=snapshot.parents, excluded=snapshot.excluded,
                foreign=entries(snapshot.foreign), sheet_nodes=entries(snapshot.sheet_nodes))


def _require(ok, message):
    if not ok:
        raise storage.StorageError(message)


def _items(value):
    if value is None:
        return ()
    return value if isinstance(value, (list, tuple)) else (value,)


def cone_roles(doc):
    """Identify the six operations through typed collections and actual dependencies."""
    q = WindowsCom().query
    part = q(doc, "IKompasDocument3D").TopPart
    sm = q(part, "ISheetMetalContainer")
    shells, cuts, bends = sm.SheetMetalRuledShells, sm.SheetMetalCuts, sm.SheetMetalBendedStraightens
    _require((shells.Count, cuts.Count, bends.Count) == (1, 1, 2),
             "Неоднозначный состав листовых операций.")
    shell, cut = shells.Item(0), cuts.Item(0)
    by_type = {op.ModelObjectType: op for op in (bends.Item(0), bends.Item(1))}
    _require(set(by_type) == {536, 537}, "Не найдена пара разгибания и сгибания.")
    cutter = q(cut, "ISheetMetalCut")
    roles = dict(profile=q(shell, "ISheetMetalBody").Sketch, shell=shell, unbend=by_type[536],
                 trimSketch=cutter.Sketch, cut=cut, rebend=by_type[537])
    for role, obj in roles.items():
        model = q(obj, "IModelObject")
        _require(model.Valid and model.ModelObjectType == TYPES[role],
                 f"Неверный тип или состояние операции {role}.")
    for child, parent in (("shell", "profile"), ("cut", "trimSketch"),
                          ("unbend", "shell"), ("rebend", "shell")):
        parents = _items(q(roles[child], "IModelObject1").Parents(2))
        _require(roles[parent].Reference in [q(p, "IModelObject").Reference for p in parents],
                 f"Неверная зависимость операции {child}.")
    bodies = _items(q(shell, "IFeature7").ResultBodies)
    _require(len(bodies) == 1 and bodies[0].Reference == cutter.Body.Reference,
             "Вырез не связан с телом обечайки.")
    return roles


def _check_links(doc, record):
    expected = cone_roles(doc)
    for role, obj in storage.resolve_roles(doc, record).items():
        _require(obj.Reference == expected[role].Reference, f"Несовпадение операции {role}.")


def _digest(record):
    return sha256(encode(record).encode("utf-8")).hexdigest()


def prepare(session, runs, case):
    """The only path that writes. The macro receives a factory, never an active part."""
    nonce = str(session.request.nonce)
    folder = runs / ("V03-" + nonce)
    folder.mkdir()
    basis, D, d, H, s, width = CASES["A" if case in ("missing", "corrupt") else case]
    p = Parameters.for_cone(D, d, H, s, width, inner=basis == "inner")
    arcs = [SimpleNamespace(cx=a["center"][0], cy=a["center"][1], radius=a["radius"],
                            a=math.radians(a["start_deg"]),
                            b=math.radians(a["start_deg"] + a["sweep_deg"]))
            for a in shell_profile(p, 0.)]

    def add(kind, visible):
        _require(kind == 4 and visible, "Ожидалась новая деталь.")
        return session.create_part()

    factory = SimpleNamespace(Documents=SimpleNamespace(Add=add))
    build(factory, WindowsCom(), arcs, None, "contact", p=p)
    session.assert_current()
    doc = session.document
    _require(not doc.PathName and storage.read_record(doc) is None,
             "Разрешена только новая пустая запись на испытательном образце.")
    record = Record(instance=nonce, input=dict(basis=basis, D=D, d=d, H=H, s=s),
                    seam=dict(mode="lap", width=width), sheet=dict(kFactor=0.5),
                    features=storage.feature_ids(doc, cone_roles(doc)))
    _check_links(doc, record)
    session.assert_current()
    if case in ("missing", "corrupt"):
        # An absent or unreadable record cannot carry the test UUID.
        part, _ = storage._context(doc)
        manager = doc.UserDataStoragesMng
        group = manager.Item(part)
        if group is None:
            group = manager.Add(part)
        marker = group.Add(NEGATIVE_MARKER)
        marker.AddObject("", nonce, "nonce")
        _require(marker.GetObject("nonce")[1] == nonce, "Не удалось пометить образец V03.")
        if case == "corrupt":
            store = group.Add(storage.NAME)
            store.AddObject("", "{", storage.KEY)
            _require(store.GetObject(storage.KEY)[1] == "{", "Не создан отрицательный образец.")
    else:
        storage.write_record(doc, record)
    session.assert_current()
    with (folder / "run.json").open("x", encoding="utf-8") as file:
        json.dump(dict(nonce=nonce, case=case, digest=_digest(record)), file)
    return folder / (case + ".m3d")


def inspect_saved(doc, runs):
    """Read-only. Only audited files below the dedicated run folder are V03 samples."""
    path = Path(doc.PathName).resolve()
    folder = path.parent
    _require(folder.parent == runs.resolve() and folder.name.startswith("V03-")
             and path.suffix.lower() == ".m3d" and path.is_file(), "Файл вне каталога V03.")
    nonce = str(UUID(folder.name[4:]))
    log = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    _require(log["nonce"] == nonce, "Не совпал UUID испытания.")
    changed = doc.Changed
    if log["case"] in ("missing", "corrupt"):
        part, _ = storage._context(doc)
        group = doc.UserDataStoragesMng.Item(part)
        marker = group.Item(NEGATIVE_MARKER) if group is not None else None
        _require(marker is not None and marker.GetObject("nonce")[1] == nonce,
                 "Не подтверждена метка отрицательного образца V03.")
    try:
        record = storage.read_record(doc)
    except RecordError:
        if log["case"] != "corrupt":
            raise
        status = "CORRUPT"
    else:
        if record is None:
            _require(log["case"] == "missing", "Потеряна запись в детали.")
            status = "MISSING"
        else:
            _require(log["case"] in CASES and record.instance == nonce and
                     _digest(record) == log["digest"], "Не совпали параметры или UUID образца.")
            _check_links(doc, record)
            status = "VERIFIED"
    _require(doc.Changed == changed, "Чтение изменило состояние документа.")
    return status
