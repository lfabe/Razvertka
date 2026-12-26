"""Reference checks for round segmented elbow 271."""
from razvertka.elements.cylinder_02.reader import Measurement as End
from razvertka.elements.cylinder_03.reader import Measurement as Sector


def nominal(m=2, **changes):
    values = dict(D=200., R=300., L1=100., L2=150., A=90., s=2., L=6., basis='outer', m=m)
    values.update({f'B{i}': 90. for i in range(1, m+3)})
    return dict(values, **changes)


def measured(layout):
    return {member.role: (Sector(shift=0., **member.inputs, errors={}, changes={}, unfolded=False)
                          if 'A1' in member.inputs else
                          End(**member.inputs, errors={}, changes={}, unfolded=False))
            for member in layout.members}
