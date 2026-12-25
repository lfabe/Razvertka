"""ID 222. Three independently seamed pipes in the XY plane of the assembly."""
import math
from decimal import Decimal

from razvertka.composite.model import Joint, KitError, Layout, Member, Pose
from ..cylinder_01.adapter import _number
from ..cylinder_02.adapter import ObliqueCylinder
from ..cylinder_03.adapter import DoubleCylinder


_FIELDS = ("D", "L1", "L2", "L3", "H", "s", "L", "B1", "B2", "B3")
_TITLES = {"left": "Левое звено", "middle": "Среднее звено", "right": "Правое звено"}


def _inputs(inputs):
    if type(inputs) is not dict or set(inputs) != {"basis", *_FIELDS}:
        raise KitError("INVALID_INPUT", "Задайте размеры «Утки», базу диаметра и три угла шва.")
    if inputs["basis"] not in ("outer", "inner"):
        raise KitError("INVALID_INPUT", "Выберите наружный или внутренний диаметр.")
    try:
        values = {key: _number(inputs[key], key) for key in _FIELDS}
    except (ValueError, OverflowError) as exc:
        raise KitError("INVALID_INPUT", str(exc)) from exc
    for key in ("L1", "L2", "L3"):
        if values[key] <= 0:
            raise KitError("INVALID_INPUT", f"Длина {key} должна быть положительной.")
    return dict(values, basis=inputs["basis"])


def _prepare(role, adapter, inputs):
    try:
        return adapter.prepare(inputs).geometry
    except (ValueError, ArithmeticError) as exc:
        raise KitError("INVALID_INPUT", f"{_TITLES[role]}. {exc}", role) from exc


def _pose(center, anchor_z, x, y, z):
    # The joint passes through (0, 0, anchor_z) in the untrimmed stock frame.
    origin = tuple(c - anchor_z*d for c, d in zip(center, z))
    return Pose(origin, x, y, z)


def solve(inputs: dict) -> Layout:
    v = _inputs(inputs)
    l1, l2, l3, h = v["L1"], v["L2"], v["L3"], v["H"]
    # Preserve decimal equality at L3 = L1 + L2 before converting to floats.
    right_x = Decimal(str(l3)) - Decimal(str(l2))
    run = float(right_x - Decimal(str(l1)))
    if run <= 0:
        raise KitError("INVALID_INPUT", "Общая длина L3 должна быть больше суммы L1 и L2.")

    length = math.hypot(run, h)
    angle = math.atan2(h, run)/2
    degrees = math.degrees(angle)
    radius = v["D"]/2 + (v["s"] if v["basis"] == "inner" else 0.)
    rise = radius*math.tan(angle)

    # Keep D in the selected basis. Only the cut elevations use the outer radius.
    common = {key: v[key] for key in ("D", "basis", "s", "L")}
    left = dict(common, H=l1+rise, A=degrees, B=v["B1"])
    middle = dict(common, H=length+2*rise, A1=degrees, A2=degrees, A3=180., B=v["B2"])
    right = dict(common, H=l2+rise, A=degrees, B=v["B3"])
    end, center = ObliqueCylinder(), DoubleCylinder()
    first = _prepare("left", end, left)
    second = _prepare("middle", center, middle)
    third = _prepare("right", end, right)

    p, q = (l1, 0., 0.), (float(right_x), h, 0.)
    normal = (math.cos(angle), math.sin(angle), 0.)
    c, u = run/length, h/length
    x, y, z = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)
    # A type 202 local Z axis runs from the cut toward the straight end.
    left_pose = _pose(p, first.stock-l1, (0., -1., 0.), z, (-1., 0., 0.))
    mid_pose = _pose(p, second.margin+rise, (u, -c, 0.), (0., 0., -1.), (c, u, 0.))
    right_pose = _pose(q, third.stock-l2, y, z, x)
    members = (Member("left", end.key, left, left_pose),
               Member("middle", center.key, middle, mid_pose),
               Member("right", end.key, right, right_pose))
    joints = (Joint("left", "middle", p, normal), Joint("middle", "right", q, normal))
    return Layout("transition.02", v, members, joints)
