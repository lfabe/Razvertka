"""Value-only form model and Tk controls for a conical branch pipe."""
import math
from types import SimpleNamespace

from cone_dialog import FIELDS, diameter_hint, draw_cone, parse_dimensions
from geometry import Parameters
from razvertka.ui.pipe import PipeForm, PipeControls as ConeControls, number


class ConeForm(PipeForm):
    fields = FIELDS
    basis_labels = ("Диаметры", "Наружные", "Внутренние")
    defaults = Parameters
    parse = staticmethod(parse_dimensions)
    draw = staticmethod(draw_cone)
    hint = staticmethod(diameter_hint)

    def profile(self):
        """Draw the measured elevation even when the trim cannot be measured."""
        D, d, h, s = (self.inputs[key] for key in ("D", "d", "H", "s"))
        if not all(v and math.isfinite(v) and v > 0 for v in (D, d, h, s)) or D <= d:
            return None
        step = s * math.hypot(1, (D-d)/(2*h))
        offset = 2*step if self.inputs["basis"] == "inner" else 0
        return SimpleNamespace(bottom=D+offset, top=d+offset, height=h, radial_step=lambda: step)
