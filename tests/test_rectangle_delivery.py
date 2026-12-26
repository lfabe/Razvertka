from copy import deepcopy
import unittest
from uuid import uuid4

from probes.v24.rectangle_delivery import EXPECTED, VERSION, RectangularPipe, verify_delivery
from tests.test_rectangular import nominal


class InstalledRectangle(unittest.TestCase):
    def test_version_and_closed_readback(self):
        e = RectangularPipe()
        ids = {k:str(uuid4()) for k in e.role_types}
        instance = str(uuid4())
        state = dict(input=True,documents=0,libraries='1'*64)
        self.assertEqual(VERSION,'0.14.0')
        self.assertEqual(EXPECTED,((nominal(),False),(nominal(L=7.),False)))
        evidence = [dict(revision=i,key=e.key,flat=flat,actual=values,solid=True,
                         instance=instance,features=ids.copy(),length=e.prepare(values).geometry.blank_length,
                         thickness=values['s']) for i,(values,flat) in enumerate(EXPECTED,1)]
        report = dict(before=state,after=state,version=VERSION,self_test=[0,0],installed=5,removed=True,
                      msi='2'*64,zip='3'*64,installed_rtw=dict(rows=evidence,
                        status=['CREATED','UPDATED'],reopened=evidence[-1],sha256='4'*64))
        verify_delivery(report)
        for field,bad in (('status',['CREATED','CREATED']),('reopened',evidence[0]),('sha256','')):
            r = deepcopy(report)
            r['installed_rtw'][field] = bad
            with self.assertRaises(ValueError):
                verify_delivery(r)
