"""Acceptance must be reproducible from measurements, even if a runner claims PASS."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from uuid import uuid4

from probes.v24 import duck_trial
from probes.v24.duck_acceptance import verify_acceptance
from tests.duck_cases import nominal


class Acceptance(unittest.TestCase):
    def setUp(self):
        roles = ['left', 'middle', 'right']
        order = roles + ['root']
        sums = {r:str(i)*64 for i,r in enumerate(order)}
        changed = {r:str(i+4)*64 for i,r in enumerate(order)}
        version = [24,0,7,0]
        ids = {r:str(uuid4()) for r in roles}
        d1 = dict(external=True, same_ids=True, placements=True, assembly_record=True,
                  flat_isolated=True, unlocked=True, restore_verified=True, clean_exit=True,
                  moved=True, version=version, ids=ids, instances=ids,
                  flat={r:'guarded' for r in roles}, original=sums, restored=sums.copy(),
                  modified=dict(sums, middle='a'*64), max_error_mm=0.)
        check = dict(counts=[4,7,4], max_error=0., ids=ids, unchanged=sums)
        d2 = dict(version=version, nominal=dict(check, displacement=True, penetration=True,
                                               flat=3, external=True), equal=dict(check, swapped=True))
        d3 = dict(version=version, cancelled=True, occupied=True,
                  interrupted=dict(phase='incomplete', saved={r:sums[r] for r in roles[:2]}))
        for k in ('first','second'):
            d3[k] = dict(instances=[str(uuid4()) for _ in order], order=order, hashes=sums)
        d4 = dict(version=version, unsaved='UNSAVED')
        for k,a,b in [('one',1,2), ('same',2,2), ('all',2,3), ('failure',3,3),
                      ('hole',3,4), ('error32',4,5)]:
            code = 'RECOVERED' if k == 'failure' else 'UNCHANGED' if a == b else 'UPDATED'
            d4[k] = dict(code=code, old=a, new=b, changed=['middle'] if k=='one' else [],
                         warnings=['Отверстие D04 32'], original=sums, final=sums if a==b else changed)
        d5 = dict(version=version)
        for i,k in enumerate(['before', *order]):
            code = 'UPDATED' if i==4 else 'RECOVERED'
            d5[k] = dict(code=code, measured_B2=42 if i==4 else 90, saved=order[:i],
                         revision=2 if i==4 else 1, hashes=changed if i==4 else sums, input_restored=True)
        d5['right']['phase'] = 'restoring'
        for k in ('cancel','write','open','unknown','external'):
            d5[k] = dict(code='CANCELLED' if k=='cancel' else 'RECOVERY_REQUIRED',
                         hashes=sums, input_restored=True)
        d6 = dict(version=version)
        for k,rejected in [('operation',['UNVERIFIED_LINK']), ('occurrence',['UNVERIFIED_ASSEMBLY']),
                           ('file',['INVALID_RECORD','UNVERIFIED_LINK','MISSING'])]:
            d6[k] = dict(code='LINK_REPAIRED', before=sums, after=changed, cancelled=True,
                         actual=nominal(), rejected=rejected)
        d6['operation']['rollback'] = 'RECOVERED'
        d7 = dict(cancel={'code':'CANCELLED','active':'root','before':sums,'after':sums.copy()},
                  invalid=dict(L3='L3',B3='B3',short='short'), old=dict(code='INVALID_RECORD', version='0.11.0',
                                                       package='4cd7f22a5f18b587344f08c96c4d1ef1805afe0238d0c5a93cad5a2dd1216284',
                                                       before=sums['left'], after=sums['left']))
        inputs = nominal()
        cases = {'nominal':{}, 'inner':dict(D=196., basis='inner', B1=0.,B2=89.,B3=359.9),
                 'equal':dict(L2=200.), 'short':dict(L1=40., L3=690.)}
        base = dict(actual=inputs, errors=[0.,0.], active='root', code='CREATED', local=[1,1,1],
                    revision=1, ids=ids, editable=list(inputs), hashes=sums,
                    instances={r:str(uuid4()) for r in order},
                    cycles={r:[2.,2.] for r in roles}, contact={r:6. for r in roles})
        for name, changes in cases.items():
            d7[name] = deepcopy(dict(base, actual=dict(inputs, **changes)))
            if name!='nominal':
                d7[name]['instances'] = {r:str(uuid4()) for r in order}
        for i,(role,key,value) in enumerate([('root','H',325.), ('left','B1',55.),
                                            ('middle','B2',130.), ('right','B3',235.)]):
            inputs = dict(inputs, **{key:value})
            d7[role] = deepcopy(dict(base, actual=inputs, active=role, code='UPDATED',
                                     editable=[key] if i else list(inputs), revision=i+2,
                                     local=[2+int(n<i) for n in range(3)], foreign=['Отверстие D04']))
        legacy = {}
        for group,count in [('cone',6),('cylinder',5)]:
            for i in range(1,count+1):
                key = f'{group}.{i:02}'
                legacy[key] = dict(key=key, created=1, edited=2, reopened=2, old_key=key,
                                   flat=key!='cone.01', solid=True, before=6., after=7.,
                                   old_hash=sums['root'], copy_hash=sums['root'])
        state = dict(libraries='a'*64, documents=0, input=True)
        self.good = dict(status='PASS', D01=d1,D02=d2,D03=d3,D04=d4,D05=d5,D06=d6,D07=d7,
                         legacy11=legacy, restored_connections=dict(before=state, after=state.copy()))

    def test_incomplete_acceptance(self):
        verify_acceptance(self.good)
        for key in self.good.keys()-{'status'}:
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_acceptance({k:v for k,v in self.good.items() if k != key})

    def test_false_pass(self):
        for path,value in [('D01.clean_exit',False), ('D02.equal.swapped',False),
                           ('D03.interrupted.saved',{}), ('D04.failure.code','UPDATED'),
                           ('D05.external.code','RECOVERED'), ('D05.right.phase','saved'),
                           ('D06.file.cancelled',False), ('D06.occurrence.rejected',['LINK_REPAIRED']),
                           ('D07.nominal.cycles.left',[2.]), ('D07.inner.errors',[0.,.002]),
                           ('D07.equal.contact.right',float('nan')), ('D07.short.errors',[0.]),
                           ('D07.left.active','right'), ('D07.middle.editable',['B1','B2']),
                           ('D07.right.local',[2,3,3]), ('D07.root.foreign',[]),
                           ('D07.inner.actual.B3',0.), ('D07.old.code','API_ERROR'),
                           ('D07.cancel.after',{}), ('D07.invalid',[]), ('D07.invalid.B3',''),
                           ('D07.cancel.active','middle'), ('D07.left.instances.root',str(uuid4())),
                           ('D07.right.cycles.extra',[2.,2.]), ('D07.old.before',None),
                           ('D07.old.package','a'*64), ('D07.old.before','b'*64),
                           ('D07.right.error','failed'),
                           ('D07.nominal.revision',True), ('D07.right.actual.B3',float('inf')),
                           ('restored_connections.after.libraries','b'*64),
                           ('restored_connections.after.documents',1)]:
            report = deepcopy(self.good)
            obj = report
            *keys, last = path.split('.')
            for k in keys:
                obj = obj[k]
            obj[last] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_acceptance(report)

    def test_legacy_restore(self):
        for key in self.good['legacy11']:
            for change in (dict(flat=key=='cone.01'), dict(error='failed'), dict(copy_hash='c'*64)):
                report = deepcopy(self.good)
                report['legacy11'][key].update(change)
                with self.subTest(key=key, change=change), self.assertRaises(ValueError):
                    verify_acceptance(report)

    def test_wrong_worker_sample(self):
        self.good['D07']['old'].update(before='a'*64, after='a'*64)
        with self.assertRaises(ValueError):
            verify_acceptance(self.good)

    def test_command(self):
        with patch('probes.v24.duck_acceptance.run_d07', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D07']), 0)
        run.assert_called_once_with()
