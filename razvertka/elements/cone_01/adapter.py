"""ID 211. One solid and an independent development."""
import math
from types import SimpleNamespace

from geometry import shell_profile
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from razvertka.kompas_v24.profile import sketch_arcs
from ruled_lap_v24 import WindowsCom, build
from ..cone_02.adapter import _number
from ..cone_02.edit import change_shell
from ..cone_02.roles import cone_roles
from .model import Apex, taper_curves


DIMENSIONS = ("A", "H", "s", "h", "L", "T")


def values(record):
    return dict(record.input, L=record.seam["width"], h=record.seam["offset"],
                T=record.seam["runout"], ending=record.seam["ending"])


def differences(a, b):
    return {k: (a[k], b[k]) for k in a if
            (a[k] != b[k] if k == "ending" else abs(a[k]-b[k]) > (1e-8 if k == "A" else .001))}


class SharpCone:
    key = "cone.01"
    title = "Конический тип 1 · острая вершина"
    group = "Патрубки"
    algorithm = 1
    native_flat = False

    def export(self, session, geometry, directory, formats):
        from .export import export
        return export(session, geometry, directory, formats)

    def form(self, measurement=None):
        from .form import SharpForm
        return SharpForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {*DIMENSIONS, "ending"}:
            raise ValueError("Укажите угол, размеры конуса и окончание шва.")
        angle, height, s, h, lap, run = (_number(inputs[k]) for k in DIMENSIONS)
        if not 0 < angle < 180 or not 0 < h < height:
            raise ValueError("Требуется 0° < A < 180° и 0 < h < H.")
        half = math.radians(angle/2)
        diameter = 2*(s*math.cos(half)+h*math.tan(half))
        ending = inputs["ending"]
        if ending == "straight":
            run = 0.
        p = Apex(angle, height, s, lap, diameter, run, ending)
        from .blank import outline
        outline(p)
        # Reject a numerically unsafe cut before creating a part or starting an edit.
        # The build still uses the measured rim on the unbent contact face.
        contact = diameter/(2*math.sin(half)) + p.tip_neutral_radius
        tuple(taper_curves(p, contact))
        return Prepared(dict(A=angle, H=height, s=s),
                        dict(mode="lap", width=lap, offset=h, runout=run, ending=ending),
                        dict(kFactor=.5), p)

    def unpack(self, record):
        if (record.features.keys() != tree.APEX_TYPES.keys() or
                record.input.keys() != {"A", "H", "s"} or
                record.seam.keys() != {"mode", "width", "offset", "runout", "ending"} or
                record.seam["mode"] != "lap" or record.sheet != {"kFactor": .5}):
            raise ValueError("Не подтверждена схема конуса с вершиной.")
        data = values(record)
        if any(type(data[k]) not in (int, float) for k in DIMENSIONS):
            raise ValueError("В записи конуса ожидались числа.")
        prepared = self.prepare(data)
        if prepared.seam != record.seam:
            raise ValueError("Не подтверждено окончание нахлёста.")
        return prepared

    def inspect_tree(self, doc, record):
        return tree.inspect_tree(doc, record)

    def measure(self, context, snapshot, record):
        from .solid import measure
        return measure(context.session.document, snapshot, values(record))

    def build(self, context, params, roles):
        from .solid import add_apex, change_apex
        study = params.geometry
        p = study.shell

        def curves(shell, radius):
            return taper_curves(study, radius)

        if roles:
            com, part, _ = change_shell(context.session, context.before, p, context.mark, curves)
            context.session.assert_current()
            change_apex(com, roles["tipSketch"], study, context.mark)
            tree.rebuild_and_inspect(context.session, context.before.record)
            return roles

        com = WindowsCom()
        factory = SimpleNamespace(Documents=SimpleNamespace(Add=lambda *_: context.create_part()))
        build(factory, com, sketch_arcs(shell_profile(p)), None, "contact", p=p,
              curve_builder=curves, native_flat=False)
        context.session.assert_current()
        doc = context.session.document
        native = com.query(doc, "IKompasDocument3D")
        sketch, tip = add_apex(com, native.TopPart, study)
        com.fit(doc, native, False, p)
        return dict(cone_roles(doc), tipSketch=sketch, tip=tip)

    def verify(self, context, roles, params):
        if roles.keys() != tree.APEX_TYPES.keys():
            raise ValueError("Не подтверждены операции конуса с вершиной.")
        if context.before and context.before.roles != tuple(sorted((k, v.Reference) for k, v in roles.items())):
            raise ValueError("Изменились ссылки на операции конуса.")

    def same(self, left, right):
        return not differences(left.inputs, right.inputs)

    def matches(self, actual, params):
        return not differences(actual.inputs, values(params))
