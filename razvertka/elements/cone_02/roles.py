"""Recognize a newly built cone before recording persistent identifiers."""
from razvertka.kompas_v24 import storage
from razvertka.kompas_v24.tree import TYPES
from ruled_lap_v24 import WindowsCom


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
