"""The periodic CAD report must actually cover every required model."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.catalog_regression import verify, OLD_PARTS, OLD_KITS
from tests import duck_cases, elbow_cases, section_elbow_cases


class PeriodicCadChecks(TestCase):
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
