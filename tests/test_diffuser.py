"""Independent chord, axis, thickness and cut checks for the reducing elbow."""
from math import atan,cos,degrees,dist,hypot,radians,sin
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.elements.cone_06.adapter import Cone6
from razvertka.elements.cylinder_02.adapter import ObliqueCylinder
from razvertka.elements.elbow_04.geometry import solve
from .diffuser_cases import diffuser,resized


def geometry(member):
    obj = Cone6() if member.key=='cone.06' else ObliqueCylinder()
    return obj.prepare(dict(member.inputs)).geometry


def end(member):
    return member.pose.point((0.,0.,geometry(member).stock))


class ReducingBend(TestCase):
    def test_end_gauges_taper_and_positions(self):
        for v,beta,psi,height,large,small,inlet,outlet in (
            (diffuser(),6.134493,7.521659,[238.729838,197.552096,198.914889],139.611126,141.125934,
             (407.141062,-138.278937,0.),(-140.999736,401.627918,0.)),
            (resized(),4.706458,8.764893,[303.548415,256.198966,261.740146],164.337861,159.752547,
             (459.323503,-162.508117,0.),(-271.240216,396.376821,0.)),
            (diffuser(1),6.053279,22.566349,[609.560174],224.671269,186.491343,
             (448.480345,-201.519655,0.),(-179.101856,420.898144,0.)),
            (diffuser(2),6.074536,11.282086,[342.689573,284.797076],159.848380,151.919136,
             (414.312788,-156.203483,0.),(-151.267801,404.512852,0.))):
            layout = solve(v)
            self.assertEqual(len(layout.members),v['m']+2)
            self.assertEqual(len(layout.joints),v['m']+1)
            first,*middle,last = layout.members
            for member,point,H,D,low in ((first,inlet,large,v['D'],v['l4']),
                                         (last,outlet,small,v['d'],v['l1'])):
                self.assertEqual(member.key,'cylinder.02')
                self.assertLess(dist(end(member),point),1e-6)
                p = geometry(member)
                self.assertAlmostEqual(p.diameter,D)
                self.assertAlmostEqual(p.low,low)
                self.assertLess(abs(p.height-H),1e-6)
                self.assertLess(abs(p.angle-psi),1e-6)
            for i,(member,ref) in enumerate(zip(middle,height,strict=True)):
                self.assertEqual(member.key,'cone.06')
                p = geometry(member)
                ang = radians(v['C']*(i+.5)/v['m'])
                self.assertLess(dist(member.pose.z,(-sin(ang),cos(ang),0.)),1e-11)
                self.assertLess(abs(p.height-ref),1e-6)
                self.assertLess(abs(degrees(atan(p.k))-beta),1e-6)
                self.assertAlmostEqual(p.lap,v['L'])
                self.assertAlmostEqual(p.step,v['s']*hypot(1.,p.k))

    def test_planes_share_nominal_outside_curve_at_every_azimuth(self):
        for v in (diffuser(1),diffuser(2),diffuser(),resized(),diffuser(4,C=180.)):
            layout = solve(v)
            for joint,first,second in zip(layout.joints,layout.members[:-1],layout.members[1:],strict=True):
                self.assertEqual((joint.first,joint.second),(first.role,second.role))
                # Intersect both nominal surfaces with one ray in the actual common plane.
                for i in range(72):
                    angle = radians(5*i)
                    nx,ny,_ = joint.normal
                    direction = ny*cos(angle),-nx*cos(angle),sin(angle)
                    def hit(m):
                        from math import sumprod
                        p = geometry(m)
                        cone = m.key=='cone.06'
                        def value(distance):
                            pt = tuple(x+y*distance-z for x,y,z in zip(joint.center,direction,m.pose.origin))
                            radius = p.radius(sumprod(pt,m.pose.z)) if cone else p.diameter/2
                            return hypot(sumprod(pt,m.pose.x),sumprod(pt,m.pose.y))-radius
                        a,b = 0.,v['D']*2
                        self.assertLess(value(a),0.)
                        self.assertGreater(value(b),0.)
                        for _ in range(42):
                            mid = (a+b)/2
                            if value(mid)>0:
                                b = mid
                            else:
                                a = mid
                        return (a+b)/2
                    self.assertAlmostEqual(hit(first),hit(second),places=7)

    def test_inner_bases_keep_the_two_different_normal_corrections(self):
        v = diffuser(2,B1=215.,B2=150.,B3=280.,B4=0.)
        outer = solve(v)
        inner = solve(dict(v,basis='inner',D=296.,d=156.))
        for i,(normal,changed) in enumerate(zip(outer.members,inner.members,strict=True)):
            x,y = geometry(normal),geometry(changed)
            self.assertEqual(normal.inputs['B'],v[f'B{i+1}'])
            self.assertEqual(changed.inputs['basis'],'inner')
            self.assertLess(dist(normal.pose.origin,changed.pose.origin),1e-9)
            self.assertAlmostEqual(x.diameter,y.diameter)
            if normal.key=='cone.06':
                self.assertAlmostEqual(x.top,y.top)
                self.assertGreater(normal.inputs['d']-changed.inputs['d'],4.)
                self.assertAlmostEqual(normal.inputs['D']-changed.inputs['D'],2*y.step)
                for f in (0.,.25,.5,.75,1.):
                    for upper in (False,True):
                        from math import atan2
                        u,w,z = y.boundary(upper,f)
                        self.assertAlmostEqual(y.radius(z)*atan2(w,u),v['L']*f)

    def test_invalid_and_boundary_cases(self):
        for fields in (dict(D=160.),dict(d=-1.),dict(m=0),dict(m=1.25),dict(m=100),
                       dict(B3=-1.),dict(B2=360.),dict(R=145.),dict(C=0.),dict(C=185.),
                       dict(s=0.),dict(d=15.),dict(L=0.),dict(L=90.),dict(l4=0.),dict(l1=-1.),
                       dict(L=float('nan')),dict(basis='x'),dict(R=1.e-5)):
            with self.subTest(fields=fields),self.assertRaises(KitError):
                solve(dict(diffuser(),**fields))
        with self.assertRaises(KitError):
            solve(dict(diffuser(),m=2))
        self.assertEqual(len(solve(diffuser(99,R=4000.)).members),101)
