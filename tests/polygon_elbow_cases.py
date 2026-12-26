"""Default polygonal elbow and synthetic measurements of its developed sections."""
from razvertka.elements.shaped_polygon.reader import Measurement
from tests.section_elbow_cases import measured as section_measured


def nominal(m=2, **changes):
    base = dict(R0=100.,n=6,Rv=8.,s=2.,L=6.,C=90.,R=300.,
                L1=100.,L2=150.,basis='inscribed',m=m)
    base.update({f'P{i}':0. for i in range(1,m+3)})
    return dict(base,**changes)


def measured(layout):
    return section_measured(layout,reader=Measurement)
