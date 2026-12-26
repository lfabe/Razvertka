"""Changing the radius mode, increasing the side count and trimming it back, ID 232."""
from razvertka.elements.shaped_polygon.adapter import PolygonPipe
from tests.test_polygon_readback import nominal
from .section_trial import run


CASES = ((nominal(),False),
         (nominal(n=8,R=120.,basis='circumscribed',P=12.,L=8.,H=315.,s=1.5,Rv=6.,C1=0.,C2=0.),True),
         (nominal(n=4,R=110.,P=-18.,C2=-9.,C1=17.),False))


if __name__=='__main__':
    raise SystemExit(run('D232', PolygonPipe(), CASES))
