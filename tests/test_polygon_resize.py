"""Keep both seam ends and the opposite wall bound to the same sketch objects."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from razvertka.kompas_v24.section import resize_polygon, retire_segments
from tests.test_polygon_geometry import polygon


class ResizePolygon(unittest.TestCase):
    def test_pairing_and_deletion_in_both_directions(self):
        for n,m in [(6,4),(4,8),(8,10),(12,6),(8,8),(6,64),(64,16)]:
            prior = polygon(n=n,Rm=240.).profile()
            future = polygon(n=m,Rm=240.).profile()
            order = [(i,bool(i%3)) for i in range(len(prior))]
            adjusted, retired = resize_polygon(order,len(future))
            self.assertEqual(len(adjusted),len(future))
            self.assertEqual(adjusted[:3],order[:3])
            self.assertEqual(adjusted[-5:],order[-5:])
            self.assertEqual(adjusted[m],order[n])
            self.assertEqual(sorted([pair for pair in adjusted if pair]+retired),order)
            for i,pair in enumerate(adjusted):
                if pair:
                    self.assertEqual(prior[pair[0]].arc,future[i].arc)
            self.assertEqual(adjusted.count(None),max(0,2*(m-n)))
            self.assertEqual(len(retired),max(0,2*(n-m)))

    def test_constraints_block_retirement_before_any_mutation(self):
        def query(obj,name):
            if name=='IDrawingObject1':
                return NS(Constraints=obj.Constraints)
            self.assertEqual(name,'IDrawingObject')
            return NS(Delete=obj.Delete)
        com = NS(query=query)
        items = [(None,NS(Constraints=None,Delete=Mock(return_value=True))) for i in range(3)]
        mark = Mock()
        items[2][1].Constraints = (object(),)
        with self.assertRaisesRegex(ValueError,'ограничен'):
            retire_segments(com,items,[(1,False),(2,False)],mark)
        self.assertFalse(mark.called or any(obj.Delete.called for _,obj in items))
        items[2][1].Constraints = None
        retire_segments(com,items,[(1,False),(2,False)],mark)
        self.assertTrue(mark.called)
        self.assertTrue(items[1][1].Delete.called and items[2][1].Delete.called)
        self.assertFalse(items[0][1].Delete.called)
