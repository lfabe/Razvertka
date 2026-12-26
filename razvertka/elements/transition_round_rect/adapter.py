"""The rectangular upper opening moves with X,Y. The circular base stays fixed."""
from ..transition_01.adapter import Transition1
from ..transition_01.geometry import Layout, Transition


class RoundBase(Layout):
    round_index = 0


class Transition2(Transition1):
    # transition.02 already identifies the linked assembly ID 222.
    key = 'transition.03'
    title = 'Переходный тип 2'
    layout = RoundBase
    defaults = Transition(A=240.,B=200.,D=380.,H=350.,R=60.)
