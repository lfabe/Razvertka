"""Profile radius selected independently of the bend radius R."""
import math

from ..cylinder_01.adapter import _number
from ..elbow_02.form import SectionElbowForm
from ..shaped_polygon.geometry import count


class PolygonElbowForm(SectionElbowForm):
    defaults = dict(basis='inscribed',R0=100.,n=6,Rv=8.,s=2.,L=6.,R=300.,C=90.,
                    L1=100.,L2=150.,m=2,P1=0.,P2=0.,P3=0.,P4=0.)
    labels = dict(R0='Радиус сечения',n='Число граней',Rv='Радиус внутри',
                  s='Толщина листа',L='Нахлёст',R='Радиус по оси',C='Угол поворота, °',
                  L1='Прямой вход',L2='Прямой выход',m='Средних секторов')
    basis_label = 'Сечение'
    bases = (('inscribed','Вписанный Rm'),('circumscribed','Описанный Rb'))
    units = 'Размеры в мм   ·   n чётное, 4–64'

    def convert(self,values,target):
        n = count(_number(values['n'],'n'))
        radius = _number(values['R0'],'R0')
        cosine = math.cos(math.pi/n)
        return dict(R0=radius*cosine if target=='inscribed' else radius/cosine)
