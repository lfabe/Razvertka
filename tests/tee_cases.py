"""Reference dimensions independent of the GUI defaults."""
def tee1():
    return dict(basis='outer',D=200.,A=90.,L1=230.,L2=260.,L3=310.,s=2.,L=6.,
                B1=24.,B2=144.,B3=264.)


def changed():
    return dict(tee1(),D=220.,A=110.,L1=265.,L2=310.,L3=335.,s=1.5,L=7.,B1=35.,B2=155.,B3=275.)


def tee2():
    return {k:v for k,v in tee1().items() if k!='A'}


def changed2():
    return {k:v for k,v in changed().items() if k!='A'}
