"""D274. Measure joints after reopening and unfold each changed external sheet."""
import math
from unittest.mock import patch

from razvertka.elements.elbow_04 import joint
from .duck_d05 import _hashes
from .duck_forms import _cycles
from .duck_probe import require
from .elbow_trial import read_kit
from .fork_trial import flatten


def measure(app,files,element,row):
    rims = {}
    real = joint.cone_caps
    def observe(*args):
        limits,errors = real(*args)
        rims[args[2].role] = list(errors.values())
        return limits,errors
    with patch.object(joint,'cone_caps',observe):
        layout,snap = read_kit(app,files,row,element)
    params = joint.check_positions(layout,snap.placements)
    row.update(rims=rims,flat={},ends={},height={},steps=joint.steps(layout,params))
    for m in layout.members:
        role = m.role
        p,reading = params[role],snap.measurements[role]
        row['height'][role] = reading.H
        if m.key=='cylinder.02':
            row['ends'][role] = snap.placements[role].pose.point((0.,0.,p.stock))
            row['psi'] = reading.A
            if row['active'] in ('root',role):
                thickness, = _cycles(app,files[role],m,reading,cycles=1)
                row['flat'][role] = dict(thickness=thickness)
        else:
            row['beta'] = math.degrees(math.atan(p.k))
            if row['active'] in ('root',role):
                row['flat'][role] = flatten(app,files[role],m,reading)
    print('ends',row['ends'],'caps',rims,'flat',row['flat'],flush=True)
    require(_hashes(files)==row['hashes'],'Изменились файлы диффузора.')
    return row
