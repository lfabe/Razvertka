"""Two perpendicular native cuts on the same end of a sheet shell."""
from dataclasses import replace
import math

from ruled_lap_v24 import check_bodies, checked, coords, model_objects
from ..cylinder_01.reader import TOL
from ..cylinder_02.model import build_trimmed, check_contact, flat_vertices
from ..cylinder_03.model import trim as two_cuts


def trim(com,context,part,p,roles):
    two_cuts(com,context,part,p,roles,
             names=('Первый срез','Поворот второго среза','Второй срез'))


def check_folded(com,part,roles,p):
    check_bodies(com,roles['shell'])
    for role,(a,b) in (('slopeCut',(-1.,0.)),('lowerCut',(0.,1.))):
        feature = com.query(roles[role],'IFeature7')
        faces = model_objects(com,feature,6,'IFace')
        checked(bool(faces),'Отсутствует срез звена')
        for face in faces:
            x,y,z = coords(face.GetPoint(.5,.5))
            nx,ny,nz = coords(face.GetNormal(.5,.5))
            checked(face.IsPlanar and abs(z-p.margin-a*x-b*y)<=TOL and
                    math.hypot(nx+a*nz,ny+b*nz)<1e-6,'Плоскость среза тройника')
    start = math.radians(p.seam_angle)
    peaks = [a for a in (3*math.pi/4,7*math.pi/4)
             if (a-start)%math.tau < 2*p.lap/p.diameter]
    return check_contact(com,part,p,peaks,height_at=p.height_at)


def check_development(com,part,p):
    vertices = flat_vertices(com,part,p)
    r = p.diameter/2
    for inner in (False,True):
        x = r-inner*p.thickness
        points = p.crests(inner)
        for i in (0,1):
            angle = math.radians(p.seam_angle)+i*p.lap/r
            radius = x+i*p.thickness
            h = p.height_at(radius*math.cos(angle),radius*math.sin(angle))
            points.append((i*p.blank_length,h))
        for station,height in points:
            checked(min(math.dist((x,station,height),v) for v in vertices)<=TOL,
                    'Кромка или стык двух срезов развёртки тройника')


def build(context,p,roles):
    if context.before:
        p = replace(p,shift=context.before.measurement.shift)
    return build_trimmed(context,p,roles,trim,check_folded,check_development)
