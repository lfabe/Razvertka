"""D253. Trace both cylindrical interfaces and both developed sheet contours."""
import math
from unittest.mock import patch

import ruled_lap_v24 as cad
from razvertka.catalog import application_catalog
from razvertka.elements.tee_03 import joint,model
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.storage import resolve_roles
from .duck_d05 import _hashes
from .duck_forms import opened
from .duck_probe import require
from .elbow_trial import read_kit


def flatten(app,path,member):
    api = cad.WindowsCom()
    with opened(app,path,discard=True) as doc:
        top = api.query(doc,'IKompasDocument3D').TopPart
        root = api.query(top,'IFeature7')
        unfold = api.query(top,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
        child = read_envelope(doc)
        require(child.role==member.role and not unfold.Unfold and root.Valid,'Проверьте звено')
        objects = resolve_roles(doc,child.record)
        p = application_catalog().get(member.key).unpack(child.record).geometry
        model.check_folded(api,top,objects,p)
        unfold.Unfold = True
        require(unfold.Unfold and root.Valid,'Отказ развёртки')
        error = model.check_development(api,top,p)
        b = math.radians(p.seam_angle)
        c,s = math.cos(b),math.sin(b)
        points = (cad.coords(v.GetPoint()) for v in cad.model_objects(api,root,8,'IVertex')
                  if v.IsTopologyVertex)
        xs,ys = zip(*((x*c+y*s,y*c-x*s) for x,y,_ in points))
        unfold.Unfold = False
        require(not unfold.Unfold and root.Valid,'Отказ сворачивания')
        model.check_folded(api,top,objects,p)
        return dict(thickness=max(xs)-min(xs),width=max(ys)-min(ys),error=error,
                    samples=sum(1 for side in (True,False) for _ in model.stations(p,side)))


def measure(app,files,element,row):
    verify = joint.verify_assembly
    curves = {}
    def observe(*args):
        curves.update(verify(*args))
        return curves
    with patch.object(joint,'verify_assembly',observe):
        layout,snap = read_kit(app,files,row,element)
    row['errors'] = [curves[m.role] for m in layout.members]
    row['flat'] = {m.role:flatten(app,files[m.role],m)
                   for m in layout.members if row['active'] in ('root',m.role)}
    row['ends'] = {r:p.pose.point((0.,0.,snap.measurements[r].H if r=='run' else 0.))
                   for r,p in snap.placements.items()}
    row['radii'] = [snap.measurements[m.role].Q for m in layout.members]
    require(row['hashes']==_hashes(files),'Разгибание изменило файлы.')
    print('curves',row['errors'],row['radii'],row['flat'],flush=True)
    return row
