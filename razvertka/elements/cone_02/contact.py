"""Inspection shared by cones with a secondary cut or apex."""
import math

import ruled_lap_v24 as cad
from geometry import shell_profile
from .roles import _items


def contact_edge(com, root, cut, shell, *, trimmed_base=False):
    points, spans = [], []
    cones = [f for f in cad.model_objects(com, root, 6, "IFace") if f.IsCone]
    for face in cones:
        if cad.coords(face.GetNormal(.5, .5))[2] >= 0:
            continue
        for obj in _items(face.LimitingEdges):
            edge = com.query(obj, "IEdge")
            if edge.IsArc or edge.IsStraight or com.query(edge.Owner, "IModelObject").Reference != cut:
                continue
            piece = cad.seam_points(edge.MathCurve, shell.height)
            if not piece:
                continue
            if any(abs(math.hypot(x, y)-shell.radius_at(z)) > .001 for x, y, z in piece):
                continue
            levels = [z for x, y, z in piece]
            spans.append((min(levels), max(levels)))
            points.extend((z, math.atan2(y, x)*shell.radius_at(z)) for x, y, z in piece)
    # A second cut moves the lower endpoint away from zero. Its actual
    # elevation is checked by the caller against the measured lower plane.
    end = None if trimmed_base else 0.
    for lo, hi in sorted(spans):
        cad.checked(end is None or abs(end-lo) <= .001, "Непрерывность кромки")
        end = hi
    cad.checked(points, "Кромка нахлёста")
    return sorted(points), cones


def check_basis(shell, body):
    cad.checked(abs(shell.origin)*shell.radius <= .001, "Смещена свободная кромка профиля")
    cad.checked(body.UnfoldType == 0 and abs(body.BendCoefficient-.5) < 1e-9,
                "Требуется коэффициент нейтрального слоя 0,50")


def check_transition(com, profile, shell):
    # The development uses the two tangent transition arcs. Their centres
    # and radii must still agree after a manual edit of the base sketch.
    arcs = cad.model_objects(com, com.query(profile, "IFeature7"), 7, "IEdge")
    measured = [(cad.coords(e.MathCurve.GetCentre()), e.MathCurve.Radius) for e in arcs]
    for spec in shell_profile(shell)[1:3]:
        cad.checked(any(math.dist(center, (*spec["center"], 0.)) <= .001 and
                        abs(radius-spec["radius"]) <= .001 for center, radius in measured),
                    "Изменены дуги перехода у шва")
