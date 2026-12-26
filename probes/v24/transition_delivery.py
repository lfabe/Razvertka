"""Installed transition commands with independent folded seam and flat strip checks."""
from math import sumprod

import ruled_lap_v24 as cad
from razvertka.elements.cone_05.reader import check_spans,spans_on_lip
from razvertka.elements.transition_01.adapter import Transition1
from razvertka.elements.transition_01.model import TransitionSurface,stations,check_development
from .duck_legacy import _solid
from .duck_probe import require
from .section_delivery import run_section,verify_section


VERSION = '0.19.0'
INITIAL = dict(basis='outer',**vars(Transition1.defaults))
CASES = ((INITIAL,False),
         (dict(INITIAL,X=15.,Y=-10.,A=320.,B=260.,D=220.,H=540.,R=56.,F=55.,L=7.),True))
SMALL = ((dict(INITIAL,A=90.,B=75.,D=50.,H=300.,R=18.,s=1.,L=2.),False),
         (dict(INITIAL,A=100.,B=80.,D=56.,H=215.,X=-4.,Y=2.,R=19.,F=138.,s=1.,L=2.5),False))


def verify_rows(rows,element,cases,*,first_revision=1):
    require(len(rows)==len(cases) and rows,'Нет данных о переходе')
    features = rows[0]['features']
    require(rows[0]['instance'] and features.keys()==element.role_types.keys()
            and len(set(features.values()))==len(features) and all(features.values()),
            'Связи переходного патрубка')
    for i,(row,(expected,flat)) in enumerate(zip(rows,cases),first_revision):
        t = element.prepare(expected).geometry
        actual = row['actual']
        require(row['revision']==i and row['key']==element.key and row['solid'] is True
                and row['instance']==rows[0]['instance'] and row['features']==features
                and row['flat'] is flat,'Состояние модели')
        require(actual.keys()==expected.keys() and actual['basis']==expected['basis']
                and not element.differences(expected,actual,expected['basis']),'Размеры перехода')
        require(row['count']==432 and 0.<=row['gap']<=.001
                and expected['L']-.001<=row['lo']<=row['hi']<=expected['L']+.001,
                'Кромка и зазор в нахлёсте')
        require(row['panels']==row['rulings']==21 and abs(row['thickness']-expected['s'])<=.001
                and abs(row['generator']-t.cone.generator(t.cone.b))<=.001,'Развёртка перехода')


def measure(session,snapshot):
    session.assert_current()
    m = snapshot.measurement
    require(m.complete and not m.changes and not snapshot.tree.issues,f'Расхождение {m.errors}')
    rec = snapshot.record
    actual = dict(basis=m.basis,**{k:getattr(m,k) for k in snapshot.element.dimensions})
    t = snapshot.element.prepare(actual).geometry
    com = cad.WindowsCom()
    doc = session.document
    part = com.query(doc,'IKompasDocument3D').TopPart
    unfold = com.query(part,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
    require(unfold.IsCreated and unfold.Unfold==m.unfolded,'Неожиданное состояние развёртки')
    root = com.query(part,'IFeature7')
    try:
        if m.unfolded:
            unfold.Unfold = False
        require(not unfold.Unfold and _solid(com,doc),'Нет согнутого тела')
        faces = cad.model_objects(com,root,6,'IFace')
        spans = spans_on_lip(com,faces,t.cone,t)
        check_spans(t.cone,spans)
        widths = [w for row in spans for _,w,_ in row]
        gap = max(abs(v) for row in spans for _,_,v in row)
        session.assert_current()
        unfold.Unfold = True
        require(unfold.Unfold,'Ошибка развёртки')
        cad.check_flat(com,root,21,t.cone)
        flat = TransitionSurface(t).side(cad.model_objects(com,root,6,'IFace'))
        straight = {e.Reference:e.GetLength(1) for f in flat for e in cad.edges(com,f) if e.IsStraight}
        check_development(t,straight.values())
        rulers,_ = stations(t)
        first = min(straight.values(),key=lambda v:abs(v-rulers[0]))
        levels = [sumprod(t.normal,cad.coords(v.GetPoint())) for v in cad.model_objects(com,root,8,'IVertex')
                  if v.IsTopologyVertex]
        row = dict(key=rec.element,revision=rec.revision,instance=rec.instance,features=rec.features,
                   actual=actual,solid=True,flat=m.unfolded,panels=len(flat),rulings=len(rulers),
                   generator=first,thickness=max(levels)-min(levels),count=len(widths),
                   gap=gap,lo=min(widths),hi=max(widths))
        print('measured',rec.revision,actual,row['lo'],row['hi'],gap,first,flush=True)
        return row
    finally:
        session.assert_current()
        if unfold.Unfold!=m.unfolded:
            unfold.Unfold = m.unfolded
        require(unfold.Unfold==m.unfolded,'Не восстановлено состояние листа')


def verify(report):
    verify_section(report,VERSION,Transition1(),CASES,verify_rows=verify_rows)


def verify_small(report):
    verify_section(report,VERSION,Transition1(),SMALL,verify_rows=verify_rows)


def run_small(driver=None):
    return run_section(VERSION,'I221S',Transition1(),SMALL,driver,measure=measure,verify_rows=verify_rows)


def run(driver=None):
    return run_section(VERSION,'I221',Transition1(),CASES,driver,measure=measure,verify_rows=verify_rows)


if __name__=='__main__':
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument('--small',action='store_true')
    raise SystemExit(run_small() if cli.parse_args().small else run())
