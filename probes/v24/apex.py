"""Compatibility with the original ID 211 experiment."""
import math

from razvertka.elements.cone_01.model import Apex as ApexStudy, taper_curves


def assess_flat(unfolded, valid, levels, thickness):
    """Necessary check only. A successful Unfold flag alone can be misleading."""
    if not unfolded or not valid or not levels or not all(map(math.isfinite, levels)):
        return False
    lo, hi = min(levels), max(levels)
    return abs(hi-lo-thickness) <= .001 and all(min(x-lo, hi-x) <= .001 for x in levels)
