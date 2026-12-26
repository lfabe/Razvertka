"""Measured straight profiles of a segmented elbow, independent of COM."""
from dataclasses import replace

from razvertka.elements.shaped_rect.reader import Measurement


def nominal(m=2, **changes):
    base = dict(A=200., B=160., Rv=8., s=2., L=6., C=90., R=300.,
                L1=100., L2=150., basis='outer', m=m)
    base.update({f'P{i}':0. for i in range(1,m+3)})
    return dict(base,**changes)


def measured(layout, reader=Measurement):
    return {item.role:reader(**item.inputs,shift=0.,changes={},errors={},unfolded=False)
            for item in layout.members}


def change(data, role, **values):
    return dict(data,**{role:replace(data[role],**values)})
