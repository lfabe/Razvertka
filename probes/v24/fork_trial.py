"""D254. Trace both conical rims, their creases and the two flat sheets."""
import math
from dataclasses import replace
from unittest.mock import patch

import ruled_lap_v24 as cad
from razvertka.catalog import application_catalog
from razvertka.elements.tee_04 import joint
from razvertka.elements.cone_06.reader import check_flat,check_contact
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.storage import resolve_roles
from .duck_d05 import _hashes
from .duck_forms import opened
from .duck_probe import require
from .elbow_trial import read_kit


def flatten(app,path,member,reading):
    api = cad.WindowsCom()
    with opened(app,path,discard=True) as doc:
        top = api.query(doc,'IKompasDocument3D').TopPart
        root = api.query(top,'IFeature7')
        unfold = api.query(top,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
        child = read_envelope(doc)
        require(child.role==member.role and not unfold.Unfold and root.Valid,'Проверьте звено')
        objects = resolve_roles(doc,child.record)
        p = application_catalog().get(member.key).unpack(child.record).geometry
        p = replace(p,shift=reading.shift,extra=reading.stock-p.stock-reading.shift)
        cuts = tuple(objects[k].Reference for k in ('lowerCut','sectionCut'))
        def contact():
            walls = [f for f in cad.model_objects(api,root,6,'IFace') if f.IsCone]
            check_contact(api,walls,p,cuts)
        contact()
        unfold.Unfold = True
        require(unfold.Unfold and root.Valid,'Отказ развёртки')
        error = check_flat(api,root,p,cuts)
        vertices = [cad.coords(v.GetPoint()) for v in cad.model_objects(api,root,8,'IVertex')
                    if v.IsTopologyVertex]
        levels = [(x+p.k*z)/math.hypot(1.,p.k) for x,y,z in vertices]
        creases = [min(math.dist(p.flat(False,t),pt) for pt in vertices) for t in p.crest_angles()]
        unfold.Unfold = False
        require(not unfold.Unfold and root.Valid,'Отказ сворачивания')
        contact()
        return dict(thickness=max(levels)-min(levels),error=error,creases=creases)


def measure_fork(app,files,element,row,checker):
    verify = checker.verify_assembly
    curves = {}
    def observe(*args):
        curves.update(verify(*args))
        return curves
    with patch.object(checker,'verify_assembly',observe):
        layout,snap = read_kit(app,files,row,element)
    row['errors'] = [curves[m.role] for m in layout.members]
    row['flat'] = {m.role:flatten(app,files[m.role],m,snap.measurements[m.role])
                   for m in layout.members if row['active'] in ('root',m.role)}
    params = checker.check_positions(layout,snap.placements)
    row['ends'] = {r:snap.placements[r].pose.point((0.,0.,p.datum+p.height)) for r,p in params.items()}
    row['bases'] = {r:p.bottom for r,p in params.items()}
    row['apex'] = {r:max(snap.placements[r].pose.point(pt)[2] for pt in joint.joint_points(p,False))
                   for r,p in params.items()}
    require(row['hashes']==_hashes(files),'Разгибание изменило файлы.')
    print('curves',row['errors'],row['apex'],row['flat'],flush=True)
    return params,snap.placements


def measure(app,files,element,row):
    measure_fork(app,files,element,row,joint)
    return row
