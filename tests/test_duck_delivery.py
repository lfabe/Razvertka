"""Offline tests for the D08 gate. No Windows Installer or KOMPAS session here."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from probes.v24 import duck_trial
from probes.v24.duck_delivery import verify_delivery


class Delivery(TestCase):
    def test_install_path_with_spaces(self):
        from probes.v24.duck_delivery import install_args
        target = Path('Проба установки')
        self.assertTrue(install_args(['msiexec','/i','sample.msi'], target)
                        .endswith(' INSTALLDIR="Проба установки"'))

    def test_d08_entry(self):
        with patch('probes.v24.duck_delivery.run', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D08']), 0)
        run.assert_called_once_with()

    def test_reject_missing_delivery_evidence(self):
        state = dict(documents=0, input=True, libraries='1'*64)
        data = dict(version='0.12.0', before=state, after=state.copy(),
                    msi='a'*64, zip='b'*64, installed=5, self_test=[0,0], removed=True)
        for k in ('local','installed_rtw'):
            data[k] = dict(created=1, seam=2, root=3, restored=3, active=['root','middle','root'],
                           angle=123., height=325., commands=['CREATED','UPDATED','UPDATED','RECOVERED'],
                           paths=[4,4,4,4], before={r:str(i)*64 for i,r in enumerate(
                               ('left','middle','right','root'))})
            data[k]['after'] = data[k]['before'].copy()
        verify_delivery(data)
        for key, value in [('removed',False), ('after.documents',1), ('after.libraries','c'*64),
                           ('self_test',[0,1]), ('installed',4), ('local.seam',1), ('local.angle',90.),
                           ('installed_rtw.paths',[4,4,4,0]), ('installed_rtw.commands',[]),
                           ('installed_rtw.after.root','a'*64), ('local.active',['root']*3),
                           ('local.restored',2), ('installed_rtw.height',300.)]:
            bad = deepcopy(data)
            obj = bad
            *prefix, field = key.split('.')
            for item in prefix:
                obj = obj[item]
            obj[field] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_delivery(bad)
