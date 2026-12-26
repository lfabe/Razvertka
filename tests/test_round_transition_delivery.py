"""Separate checks for a round-base transition through both RTW commands."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.round_transition_delivery import CASES,Transition2
from probes.v24.transition_delivery import verify_rows,Transition1


class RoundTransitionTrial(TestCase):
    def test_round_base_is_not_a_saved_type1_document(self):
        element = Transition2()
        rows = [dict(actual=v,revision=i,features={k:str(j+1) for j,k in enumerate(element.role_types)},
                     key='transition.03',instance='trial',solid=True,flat=flat,thickness=v['s'],
                     gap=.0004,lo=v['L']-.0005,hi=v['L']+.0005,count=432,
                     generator=g,panels=21,rulings=21)
                for i,((v,flat),g) in enumerate(zip(CASES,(355.573982,421.875071)),1)]
        verify_rows(rows,element,CASES)
        with self.assertRaises(ValueError):
            verify_rows(rows,Transition1(),CASES)
        for field,value in [('thickness',2.),('key','transition.02'),('key','transition.01'),
                            ('actual',dict(CASES[1][0],X=20.)),('actual',dict(CASES[1][0],F=48.))]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                test = deepcopy(rows)
                test[1][field] = value
                verify_rows(test,element,CASES)
