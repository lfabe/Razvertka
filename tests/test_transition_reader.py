"""Check that the physical edge contributes to the editing decision."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from razvertka.elements.transition_01.adapter import Transition1
from razvertka.elements.transition_01.geometry import Layout,Transition
from razvertka.elements.transition_01.reader import measure


class ReadTransition(TestCase):
    def test_confirm_folded_width_and_signed_manual_changes(self):
        from razvertka.elements.transition_01 import reader
        e = Transition1()
        p = Transition(X=18.,Y=-12.,H=480.)
        t = Layout(p)
        saved = e.prepare(dict(basis='outer',**vars(Transition())))
        record = SimpleNamespace(input=saved.input,seam=saved.seam)
        snapshot = SimpleNamespace(unfolded=False)
        data = (('profiles',),t)
        with patch.object(reader,'read_shell',return_value=data), patch.object(
                reader,'read_seam',return_value=6.) as check:
            measured = measure(None,snapshot,record,e)
            check.assert_called_once()
            self.assertTrue(measured.complete)
            self.assertEqual(measured.changes,dict(X=(0.,18.),Y=(0.,-12.),H=(400.,480.)))
            self.assertEqual(measured.profiles,t.profiles)
        with patch.object(reader,'read_shell',return_value=data), patch.object(
                reader,'read_seam',side_effect=ValueError('Разрыв')):
            bad = measure(None,snapshot,record,e)
            self.assertFalse(bad.complete)
            self.assertIn('Разрыв',bad.errors['model'])
            self.assertIsNone(bad.L)
