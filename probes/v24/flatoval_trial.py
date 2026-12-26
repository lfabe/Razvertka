"""Flat oval: nominal shape, 1 mm end margin on the lip and signed angles."""
from razvertka.elements.shaped_flatoval.adapter import FlatOvalPipe
from tests.test_flatoval_readback import nominal
from .section_trial import run


CASES = ((nominal(),False),
         (nominal(A=140.,B=220.,H=320.,basis='inner',P=32.,s=1.5,L=7.,C1=0.,C2=0.),True),
         (nominal(A=180.,B=275.,P=-20.,C1=19.,C2=-13.,L=12.),False))


if __name__=='__main__':
    raise SystemExit(run('D233',FlatOvalPipe(),CASES))
