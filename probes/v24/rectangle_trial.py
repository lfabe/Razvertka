"""Nominal, two square ends, signed cuts, displaced seam and basis conversion, ID 231."""
from razvertka.elements.shaped_rect.adapter import RectangularPipe
from tests.test_rectangular import nominal
from .section_trial import run

CASES = ((nominal(),False),
         (nominal(A=175.,B=147.,basis='inner',P=59.5,L=7.,H=310.,s=1.5,Rv=6.,C1=0.,C2=0.),True),
         (nominal(P=-13.,C2=-12.,C1=22.),False))


if __name__=='__main__':
    raise SystemExit(run('D231',RectangularPipe(),CASES))
