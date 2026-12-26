"""Evidence from the supplied worker must cover both revisions and the real cut."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.transition_delivery import CASES, verify_rows, Transition1


class TransitionTrial(TestCase):
    def test_real_profile_revisions_and_cut(self):
        element = Transition1()
        rows = [dict(actual=v,revision=i,features={k:str(j+1) for j,k in enumerate(element.role_types)},
                     key=element.key,instance='trial',solid=True,flat=flat,thickness=2.,
                     gap=.0004,lo=v['L']-.0005,hi=v['L']+.0005,count=432,
                     generator=g,panels=21,rulings=21)
                for i,((v,flat),g) in enumerate(zip(CASES,(407.127881,544.562610)),1)]
        verify_rows(rows,element,CASES)
        for field,value in (('lo',6.998),('hi',7.0012),('gap',.002),('count',431),('flat',False),
                            ('solid',False),('thickness',2.5),('generator',530.),('panels',20),
                            ('rulings',20),('features',{}),('instance','other'),
                            ('actual',dict(CASES[1][0],Y=10.))):
            with self.subTest(field=field), self.assertRaises(ValueError):
                copied = deepcopy(rows)
                copied[-1][field] = value
                verify_rows(copied,element,CASES)
