"""Independent cases for a reducing bend (ID 274)."""


def diffuser(m=3,**change):
    values = dict(basis='outer',D=300.,d=160.,s=2.,L=6.,R=400.,C=90.,l4=100.,l1=120.,m=m)
    values.update({f'B{i+1}':90. for i in range(m+2)})
    return dict(values,**change)


def resized():
    return diffuser(D=320.,d=180.,s=1.5,L=7.,R=450.,C=105.,l4=115.,l1=132.,B1=115.)
