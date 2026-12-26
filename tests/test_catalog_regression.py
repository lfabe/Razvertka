"""The periodic CAD report must actually cover every required model."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.catalog_regression import verify, OLD_PARTS, OLD_KITS
from tests import duck_cases, elbow_cases, section_elbow_cases


class PeriodicCadChecks(TestCase):
    def test_partial_report_never_becomes_a_finished_row(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from probes.v24.catalog_regression import write_report
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            path = folder/'report.json'
            with self.assertRaises(ValueError):
                write_report(folder,dict(first=True,invalid=float('nan')))
            self.assertFalse(path.exists())
            write_report(folder,dict(done=1))
            saved = path.read_bytes()
            with self.assertRaises(FileExistsError):
                write_report(folder,dict(done=2))
            self.assertEqual(path.read_bytes(),saved)
            self.assertEqual(list(folder.iterdir()),[path])

    def test_missing_sample_or_damaged_copy_is_not_a_pass(self):
        state = dict(documents=0,input=True,libraries='b'*64)
        parts = {key:dict(key=key,old_key=key,solid=True,flat=key!='cone.01',
                          before=6.,after=7.,created=1,edited=2,reopened=2,
                          old_hash='a'*64,copy_hash='a'*64) for key in OLD_PARTS}
        inputs = {'transition.02':duck_cases.nominal(), 'elbow.01':elbow_cases.nominal(1),
                  'elbow.02':section_elbow_cases.nominal()}
        kits = {k:dict(count=n,errors=[1e-12]*(n-1),unfolded=n,links=True,unchanged=True,actual=inputs[k])
                for k,n in OLD_KITS.items()}
        result = dict(before=state,after=state.copy(),parts=parts,kits=kits)
        self.assertEqual(len(parts)+len(kits),17)
        verify(result)
        for key,value in [('solid',False),('old_key','cone.01'),('copy_hash','b'*64),
                          ('flat',False),('reopened',1),('before',7.)]:
            altered = deepcopy(result)
            altered['parts']['shaped.polygon'][key] = value
            with self.assertRaises(ValueError):
                verify(altered)
        for key,value in [('errors',[0.,0.]),('unfolded',3),('links',False),('unchanged',False),
                          ('actual',{}),('actual',section_elbow_cases.nominal(1))]:
            altered = deepcopy(result)
            altered['kits']['elbow.02'][key] = value
            with self.assertRaises(ValueError):
                verify(altered)
        del result['parts']['cone.01']
        with self.assertRaises(ValueError):
            verify(result)

    def _r022(self):
        from tests import polygon_elbow_cases,tee_cases
        from probes.v24.catalog_regression import R22_KITS
        from razvertka.catalog import application_catalog
        registry = application_catalog()
        state = dict(documents=0,input=True,libraries='b'*64)
        parts = {key:dict(key=key,old_key=key,solid=True,flat=key!='cone.01',
                          before=6.,after=7.,created=1,edited=2,reopened=2,
                          old_hash='a'*64,copy_hash='a'*64) for key in OLD_PARTS}
        inputs = {'transition.02':duck_cases.nominal(), 'elbow.01':elbow_cases.nominal(1),
                  'elbow.02':section_elbow_cases.nominal(),'elbow.03':polygon_elbow_cases.nominal(),
                  'tee.01':tee_cases.changed()}
        kits = {k:dict(count=n,errors=[1e-12]*(3 if k=='tee.01' else n-1),
                       unfolded=n,links=True,unchanged=True,actual=inputs[k]) for k,n in R22_KITS.items()}
        for k in ('transition.01','transition.03'):
            e = registry.get(k)
            actual = dict(basis='outer',**vars(e.defaults))
            shape = e.prepare(actual).geometry
            parts[k] = dict(old_hash='a'*64,copy_hash='a'*64,links=True,expected=actual,
                current=dict(revision=2,key=k,solid=True,flat=True,features={x:x for x in e.role_types},
                             instance='a',actual=actual,panels=21,rulings=21,count=432,gap=0.,
                             thickness=actual['s'],generator=shape.cone.generator(shape.cone.b),
                             lo=actual['L'],hi=actual['L']))
        result = dict(before=state,after=state.copy(),parts=parts,kits=kits)
        self.assertEqual(len(parts)+len(kits),21)
        return result

    def test_r026_requires_all_25_and_two_rims_of_each_pair(self):
        from probes.v24.catalog_regression import R26_KITS,verify_026
        from tests.tee_cases import changed2
        from tests.branch_cases import seated
        from tests.fork_cases import turned
        from tests.asym_cases import shifted

        result = self._r022()
        for key,values in (('tee.02',changed2()),('tee.03',seated()),
                           ('tee.04',turned()),('tee.05',shifted())):
            count = R26_KITS[key]
            result['kits'][key] = dict(count=count,unfolded=count,actual=values,errors=[.0002]*count,
                                       links=True,unchanged=True)
        self.assertEqual(len(result['parts'])+len(result['kits']),25)
        verify_026(result)
        for key in ('tee.02','tee.03','tee.04','tee.05'):
            data = deepcopy(result)
            del data['kits'][key]
            with self.assertRaises(ValueError):
                verify_026(data)
            for field,value in (('errors',[0.]),('unfolded',1),('errors',[.002]*R26_KITS[key])):
                data = deepcopy(result)
                data['kits'][key][field] = value
                with self.assertRaises(ValueError):
                    verify_026(data)

    def test_r022_requires_21_previous_entries_three_tee_joints_and_both_transitions(self):
        from probes.v24.catalog_regression import verify_022
        result = self._r022()
        verify_022(result)
        for key in ('transition.01','transition.03'):
            for field,bad in (('count',431),('gap',.0011),('panels',20),('revision',1)):
                data = deepcopy(result)
                data['parts'][key]['current'][field] = bad
                with self.assertRaises(ValueError):
                    verify_022(data)
        data = deepcopy(result)
        data['kits']['tee.01']['errors'] = [0.,0.]
        with self.assertRaises(ValueError):
            verify_022(data)
        del result['kits']['elbow.03']
        with self.assertRaises(ValueError):
            verify_022(result)

    def test_resume_keeps_previous_rows_but_never_changes_session_or_reopens_a_finished_run(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from probes.v24.catalog_regression import _series,write_report
        state = dict(documents=0,input=True,libraries='b'*64)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            original = _series(folder,state,'R022')
            row = folder/'tee.01'
            row.mkdir()
            write_report(row,dict(status='done'))
            saved = (row/'report.json').read_bytes()
            self.assertEqual(_series(folder,state,'R022'),original)
            for code,other in (('R018',state),('R022',dict(state,libraries='a'*64))):
                with self.assertRaises(ValueError):
                    _series(folder,other,code)
            write_report(folder,original)
            with self.assertRaises(ValueError):
                _series(folder,state,'R022')
            self.assertEqual((row/'report.json').read_bytes(),saved)
