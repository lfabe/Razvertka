"""Measure both transition sketches, verify ruling correspondence and folded contact."""
from dataclasses import dataclass

import ruled_lap_v24 as cad
from razvertka.kompas_v24.section import _read_edge
from ..cone_02.reader import _folded
from ..cone_05.reader import rulings,spans_on_lip,check_spans,check_contact
from ..cone_05.trim import COUNT
from .guides import recover


@dataclass(frozen=True)
class Measurement:
    A: float | None
    B: float | None
    D: float | None
    H: float | None
    X: float | None
    Y: float | None
    R: float | None
    F: float | None
    s: float | None
    L: float | None
    profiles: tuple
    fingerprint: tuple
    changes: dict
    errors: dict
    unfolded: bool
    basis: str = 'outer'

    @property
    def complete(self):
        return not self.errors and self.L is not None and len(self.profiles)==2


def read_shell(snapshot,element):
    com = cad.WindowsCom()
    q = com.query
    roles = snapshot.roles
    body = q(roles['shell'],'ISheetMetalBody')
    shell = q(body,'ISheetMetalRuledShell')
    loft = q(body,'ISheetMetalLinearRuledShell')
    cad.checked(body.ThicknessDirection and body.UnfoldType==0 and
                abs(body.BendCoefficient-.5)<1.e-9 and shell.RuledBorder==1 and
                not shell.UseSegmentation and not loft.AutoSegmentation and loft.EdgesCount==22,
                'Настройки переходной обечайки')
    ends = rulings(loft)

    def edges(role):
        return cad.model_objects(com,q(roles[role],'IFeature7'),7,'IEdge')

    profiles = [tuple(_read_edge(e,z) for e in edges(role))
                for role,z in (('profile',0.),('upperProfile',ends[1][2]))]
    layout = recover(element.layout,profiles,ends,body.Thickness)
    cut = edges('trimSketch')
    cad.checked(len(cut)==COUNT+3 and all(e.IsSketchEdge and e.IsStraight for e in cut),
                'Кромка подрезки нахлёста перехода')

    def point(pt):
        return tuple(round(x,7) for x in pt)

    def sketch(wire):
        return tuple(sorted((point(a.center) if a.arc else (),round(a.length(),7),
                             tuple(sorted((point(a.start),point(a.end))))) for a in wire))

    lines = tuple(sorted(tuple(sorted(point(cad.coords(e.GetPoint(u))) for u in (True,False)))
                         for e in cut))
    return (body.Thickness,*(sketch(w) for w in profiles),lines,ends),layout


def read_seam(folded,layout):
    com = cad.WindowsCom()
    root = com.query(folded.roles['shell'].Part,'IFeature7')
    faces = cad.model_objects(com,root,6,'IFace')
    spans = spans_on_lip(com,faces,layout.cone,layout)
    width = check_spans(layout.cone,spans)
    check_contact(faces,layout)
    return width


def measure(doc,snapshot,record,element):
    values = dict.fromkeys(element.dimensions)
    state,profiles = (),()
    errors = {}
    saved = dict(record.input,L=record.seam['width'])
    try:
        state,layout = read_shell(snapshot,element)
        profiles = layout.profiles
        values.update(vars(layout.inputs),L=None)
        def fingerprint(tree):
            return read_shell(tree,element)[0]
        with _folded(doc,snapshot,record,lambda t:t,fingerprint) as folded:
            values['L'] = read_seam(folded,layout)
    except Exception as exc:
        errors['model'] = str(exc) or 'Не удалось проверить переходный патрубок.'
    changes = {}
    if not errors:
        changes = element.differences(saved,values,'outer')
        for key in values:
            if key not in changes:
                values[key] = saved[key]
    return Measurement(**values,profiles=profiles,fingerprint=state,changes=changes,
                       errors=errors,unfolded=snapshot.unfolded)
