"""A two-sided extrusion may hit v24 Boolean error 34 for a particular tool extent."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch, call

from razvertka.elements.cylinder_02.model import apply_cut
from tests.test_polygon_geometry import polygon


class SectionCutter(unittest.TestCase):
    def setUp(self):
        self.p = polygon(n=4,L=7.)
        self.session = NS(assert_current=Mock())
        self.ctx = NS(before=True,mark=Mock(),session=self.session)
        self.com = NS(query=lambda obj,name:obj)
        self.cutter = Mock()
        self.roles = dict(baseCut=self.cutter,baseSketch=Mock())

    def trim(self, *errors, fallback=True):
        sequence = iter(errors)
        def rebuild():
            self.cutter.ObjectError = next(sequence)
            self.cutter.Valid = not self.cutter.ObjectError
            return True
        self.cutter.Update.side_effect = rebuild
        extra = dict(retry_depth=self.p.cut_depth/2+5.) if fallback else {}
        with patch('razvertka.elements.cylinder_02.model._contour') as sketch:
            apply_cut(self.com,self.ctx,None,self.p,self.roles,'base',None,
                      self.p.contour(False),'Срез',depth=self.p.cut_depth,**extra)
            sketch.assert_called_once()

    def test_change_only_extent_after_boolean_failure(self):
        self.trim(34,0)
        self.assertEqual(self.cutter.SetDepth.call_args_list,
                         [call(True,204.),call(False,204.),call(True,107.),call(False,107.)])
        self.assertEqual(self.session.assert_current.call_count,2)
        self.assertGreater(107.,self.p.B/2+self.p.s)

    def test_no_repeat_or_masking(self):
        for errors,enabled,attempts in [((34,),False,1),((32,),True,1),((34,34),True,2)]:
            self.cutter.reset_mock()
            with self.subTest(errors=errors),self.assertRaisesRegex(RuntimeError,'Срез'):
                self.trim(*errors,fallback=enabled)
            self.assertEqual(self.cutter.Update.call_count,attempts)
        self.cutter.reset_mock()
        self.trim(0)
        self.assertEqual(self.cutter.Update.call_count,1)
