"""Value objects in assembly coordinates. No document handles or COM objects."""
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


Point = tuple[float, float, float]


@dataclass(frozen=True)
class Outcome:
    code: str
    revision: int | None
    warnings: tuple[str, ...]
    backup: Path | None
    paths: tuple[Path, ...] = ()


class KitError(RuntimeError):
    def __init__(self, code: str, message: str, role: str | None = None):
        super().__init__(message)
        self.code = code
        self.role = role


@dataclass(frozen=True)
class Pose:
    """Local origin and axes expressed in the assembly frame."""
    origin: Point
    x: Point
    y: Point
    z: Point

    def point(self, p: Point) -> Point:
        u, v, w = p
        return tuple(o + u*x + v*y + w*z
                     for o, x, y, z in zip(self.origin, self.x, self.y, self.z))


@dataclass(frozen=True)
class Member:
    role: str
    key: str
    inputs: Mapping
    pose: Pose

    def __post_init__(self):
        object.__setattr__(self, "inputs", MappingProxyType(dict(self.inputs)))


@dataclass(frozen=True)
class Occurrence:
    role: str
    instance: str
    key: str
    occurrence: str
    file: str
    pose: Pose
    fixed: bool


@dataclass(frozen=True)
class Joint:
    first: str
    second: str
    center: Point
    normal: Point


@dataclass(frozen=True)
class HalfJoint(Joint):
    """Half an ellipse, measured from the tangent towards the transverse axis."""
    across: Point = (0.,0.,1.)
    start: float = 90.


@dataclass(frozen=True)
class Layout:
    key: str
    inputs: Mapping
    members: tuple[Member, ...]
    joints: tuple[Joint, ...]

    def __post_init__(self):
        object.__setattr__(self, "inputs", MappingProxyType(dict(self.inputs)))
