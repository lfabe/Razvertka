"""Check the actual curved joint in assembly coordinates and on both real bodies."""
import math

from ruled_lap_v24 import coords,model_objects
from razvertka.composite.model import KitError
from ..cylinder_01.reader import TOL
from .adapter import Tee3
from .geometry import Header
from .legs import Run,Tap
from .model import check_seam,on_boundary,verify_curve


def require(ok,message,role):
    if not ok:
        raise KitError('UNVERIFIED_JOINT',message,role)


def check_positions(layout,actual):
    expected = Tee3().prepare(dict(layout.inputs))
    require(actual.keys()=={'run','tap'} and len(layout.members)==2,
            'Не подтверждены обе части тройника.','root')
    for m,target in zip(layout.members,expected.members):
        require((m.role,m.key,m.inputs)==(target.role,target.key,target.inputs)
                and not Tee3.moved(actual[m.role].pose,target.pose,layout),
                'Проверьте положение и размеры врезки.',m.role)


def check_tool(p,f):
    if not f.IsCylinder or abs(f.Radius-p.cutter)>TOL:
        return False
    normals = [coords(f.GetNormal(t,.5)) for t in (.25,1.25)]
    return (all(abs(math.sumprod(n,p.axis))<1e-9 for n in normals)
            and abs(math.sumprod(*normals))<.999999
            and abs(p.tool_radius_at(*coords(f.GetPoint(.5,.5)))-p.cutter)<=TOL)


def check_stock(api,p,walls,caps,role):
    # A branch cut removes the far rim of the tap. The run keeps both rims.
    ends = (0.,p.height) if isinstance(p,Header) else (0.,)
    require(len(walls)==8 and len(caps)==4*len(ends),'Проверьте число стенок и торцов.',role)
    for arc in p.profile():
        for depth in (0.,p.thickness):
            radius = arc['radius']-depth
            cx,cy = arc['center']
            faces = [f for f in walls if abs(f.Radius-radius)<=TOL]
            for t in (.5,0.,1.):
                a = math.radians(arc['start_deg']+t*arc['sweep_deg'])
                x,y = cx+radius*math.cos(a),cy+radius*math.sin(a)
                for z in ends:
                    faces = [f for f in faces if 0<=f.GetDistanceToPoint(x,y,z)<=TOL]
                    if t==.5:
                        require(any(0<=f.GetDistanceToPoint(x,y,z)<=TOL for f in caps),
                                'Изменена кромка свободного торца.',role)
                if isinstance(p,Header):
                    continue
                z = p.height_at(x,y)
                faces = [f for f in faces if on_boundary(api,f,x,y,z)]
            require(len(faces)==1,'Не подтверждена стенка по обеим кромкам.',role)
            walls.remove(faces[0])


def verify_piece(api,part,p,role):
    faces = model_objects(api,api.query(part,'IFeature7'),6,'IFace')
    require(faces,'Отсутствуют грани звена.',role)
    body = api.query(faces[0].Body,'IBody7')
    require(body.IsSolid,'Нет твёрдого тела.',role)
    walls,caps,sides,cut,other = [],[],[],[],[]
    for f in faces:
        require(api.query(f.Body,'IBody7').Reference==body.Reference,'Несколько тел.',role)
        owner = api.query(api.query(f,'IModelObject').Owner,'IModelObject')
        if owner.ModelObjectType==26 and check_tool(p,f):
            cut.append(f)
        elif owner.ModelObjectType in (26,77,78):
            other.append(f)
        elif f.IsCylinder:
            normals = [coords(f.GetNormal(t,.5)) for t in (.25,1.25)]
            require(all(abs(n[2])<1e-9 for n in normals)
                    and abs(math.sumprod(*normals))<.999999,'Наклонена стенка врезки.',role)
            walls.append(f)
        elif f.IsPlanar:
            nz = abs(coords(f.GetNormal(.5,.5))[2])
            require(nz<1e-9 or abs(nz-1)<1e-9,'Неизвестный скос.',role)
            (sides if nz<1e-9 else caps).append(f)
        else:
            raise KitError('UNVERIFIED_JOINT','Лишняя грань у врезки.',role)
    require(len(sides)==2 and len(cut)==(1 if isinstance(p,Header) else 4),
            'Проверьте вырез, дальнюю стенку и шов.',role)
    require(not any(f.IsConnectedWith(c) for c in caps+cut+sides for f in other),
            'Сторонний вырез пересекает кромку врезки.',role)
    check_stock(api,p,walls,caps,role)
    try:
        check_seam(api,faces,p)
        return verify_curve(api,p,cut)
    except RuntimeError as exc:
        raise KitError('UNVERIFIED_JOINT',str(exc),role) from exc


def verify_assembly(api,parts,layout,actual):
    check_positions(layout,actual)
    errors = {}
    for m,element in zip(layout.members,(Run(),Tap())):
        p = element.prepare(dict(m.inputs)).geometry
        errors[m.role] = verify_piece(api,parts[m.role],p,m.role)
    return errors
