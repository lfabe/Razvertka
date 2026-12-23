"""Shared four-arc shell profile for ruled sheet bodies."""
from contextlib import contextmanager
import math
from types import SimpleNamespace

from ruled_lap_v24 import checked


def sketch_arcs(specs):
    return [SimpleNamespace(cx=a["center"][0], cy=a["center"][1],
                            radius=a["radius"], a=math.radians(a["start_deg"]),
                            b=math.radians(a["start_deg"] + a["sweep_deg"]))
            for a in specs]


@contextmanager
def edit_sketch(com, obj):
    sketch = com.query(obj, "ISketch")
    doc = sketch.BeginEdit()
    checked(doc is not None, "Открытие эскиза")
    try:
        view = com.query(doc, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
        yield sketch, com.query(view, "IDrawingContainer")
    finally:
        checked(sketch.EndEdit(), "Завершение эскиза")


def update_arcs(com, geo, specs, mark):
    # Match arcs by connectivity, independent of their collection order.
    checked(geo.Arcs.Count == len(specs) and len(specs) in (4,5), "Число дуг профиля")
    arcs = [com.query(geo.Arcs.Item(i), "IArc") for i in range(len(specs))]
    ordered = []
    point = None
    while arcs:
        if point is None:
            matches = [a for a in arcs if (a.Angle2-a.Angle1) % 360 > 180 and not a.Direction]
        else:
            matches = [a for a in arcs if math.dist((a.X1, a.Y1), point) <= .001]
        checked(len(matches) == 1, "Порядок дуг профиля")
        arc = matches[0]
        point = arc.X2, arc.Y2
        ordered.append(arc)
        arcs.remove(arc)
    for arc, spec in zip(ordered, specs):
        old = (arc.Xc, arc.Yc, arc.Radius, arc.Angle1, arc.Angle2)
        new = (*spec["center"], spec["radius"], spec["start_deg"], spec["end_deg"])
        if all(abs(x-y) < 1e-9 for x, y in zip(old, new)) and not arc.Direction:
            continue
        arc.Xc, arc.Yc, arc.Radius, arc.Angle1, arc.Angle2 = new
        arc.Direction = False
        checked(com.query(arc, "IDrawingObject").Update(), "Изменение дуги профиля")
        mark()
