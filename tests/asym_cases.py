"""Control measurements from the drawing of tee 255."""


def unequal():
    return dict(basis='outer',Dtr=300.,dtr=160.,Ltr=400.,dp=140.,Lp=380.,
                Ar=50.,s=2.,L=6.,B1=180.,B2=180.)


def shifted():
    return dict(basis='outer',Dtr=320.,dtr=180.,Ltr=430.,dp=205.,Lp=420.,
                Ar=55.,s=1.5,L=7.,B1=165.,B2=215.)
