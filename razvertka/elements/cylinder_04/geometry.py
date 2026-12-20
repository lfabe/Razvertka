"""Two inclined half-planes meeting above the diameter X=0."""
from dataclasses import dataclass
import math

from razvertka.elements.cylinder_02.geometry import RotatedShell


@dataclass(frozen=True)
class Ridge(RotatedShell):
    left: float = 25.
    right: float = 35.
    seam_angle: float = 0.
    margin: float = 5.  # Actual distance from the profile sketch to the ridge.

    def __post_init__(self):
        super().__post_init__()
        for key, angle in (("C1", self.left), ("C2", self.right), ("B", self.seam_angle)):
            limit = 360 if key == "B" else 90
            if type(angle) not in (int, float) or not 0 <= angle < limit:
                raise ValueError(f"Задайте 0° ≤ {key} < {limit}°.")
        if self.left == self.right == 0:
            raise ValueError("Для двух прямых торцов выберите тип 1.")
        if any(0 < t*self.diameter/2 <= .001 for t in self.slopes):
            raise ValueError("Перепад наклонного участка должен превышать 0,001 мм.")
        if not math.isfinite(self.margin) or self.margin <= .001:
            raise ValueError("Обечайка должна перекрывать вершину среза.")
        if self.low <= .001:
            raise ValueError("Срез достигает основания. Увеличьте H или уменьшите угол.")
        # Extrema of X on the actual raised lip and its tangent transitions.
        for arc in self.profile():
            xs = [arc["start"][0], arc["end"][0]]
            for angle, sign in ((0, 1), (180, -1)):
                if (angle-arc["start_deg"]) % 360 <= arc["sweep_deg"]:
                    xs.append(arc["center"][0] + sign*arc["radius"])
            if min(map(self.height_at, xs)) <= .001:
                raise ValueError("Срез достигает основания у нахлёста. Измените H, B или углы.")

    @property
    def slopes(self):
        return math.tan(math.radians(self.left)), math.tan(math.radians(self.right))

    @property
    def stock(self):
        return self.height + self.margin

    @property
    def low(self):
        return self.height - self.diameter/2*max(self.slopes)

    def height_at(self, x):
        left, right = self.slopes
        return self.height - max(-x*left, x*right)

    @property
    def ends(self):
        b = math.radians(self.seam_angle)
        r = self.diameter/2
        return tuple(self.height_at(r*math.cos(t)) for t in (b, b+self.lap/r))

    def contour(self):
        extent = self.diameter/2 + self.thickness + 10.
        rim = [(x, 0., self.stock-self.height_at(x)) for x in (-extent, 0., extent)]
        end = max(self.stock, *(point[2] for point in rim)) + extent
        return rim + [(extent, 0., end), (-extent, 0., end)]

    def crests(self, inner):
        """Developed distances to X=0, measured along the neutral arc of each bend."""
        stations = []
        offset = 0.
        for arc in self.profile():
            neutral = arc["radius"]-self.thickness/2
            radius = arc["radius"]-(self.thickness if inner else 0.)
            ratio = -arc["center"][0]/radius
            if abs(ratio) <= 1.:
                root = math.degrees(math.acos(ratio))
                for angle in (root, -root):
                    delta = (angle-arc["start_deg"]) % 360
                    if delta > 360-1e-9:
                        delta = 0.
                    if delta <= arc["sweep_deg"]+1e-9:
                        stations.append(offset + neutral*math.radians(delta))
            offset += neutral*math.radians(arc["sweep_deg"])
        result = []
        for x in sorted(stations):
            if not result or x-result[-1] > 1e-7:
                result.append(x)
        return result
