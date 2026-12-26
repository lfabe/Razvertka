"""Two independent reference cases for an oblique branch."""
def inset():
    return dict(basis='outer',N=1,D=300.,d=120.,s=2.,L=6.,A=60.,C=15.,
                L1=620.,L2=210.,L3=300.,L4=3.,L5=12.,B1=270.,B2=30.)


def seated():
    return dict(basis='outer',N=2,D=320.,d=140.,s=1.5,L=7.,A=75.,C=-20.,
                L1=720.,L2=250.,L3=330.,L4=0.,L5=0.,B1=245.,B2=105.)
