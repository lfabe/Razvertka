"""D255. Verify the common outer curve and independent inner edges in assembly space."""
import math

from razvertka.elements.tee_05 import joint
from .fork_trial import measure_fork


def measure(app,files,element,row):
    params,placements = measure_fork(app,files,element,row,joint)
    outer,inner = joint.profiles(params,placements)
    row['offset'] = outer[0][0][0]
    row['half_chord'] = abs(outer[0][0][1])
    row['join'] = max(math.dist(a,b) for a,b in outer)
    row['step'] = max(math.dist(a,b) for a,b in inner)
    row['angle'] = 90.-math.degrees(math.atan(params['central'].slopes[1]))
    return row
