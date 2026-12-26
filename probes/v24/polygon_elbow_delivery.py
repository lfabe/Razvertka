"""D273/I273. One saved kit for the installed commands and the direct measurements."""
from razvertka.elements.elbow_03.adapter import PolygonElbow
from tests.polygon_elbow_cases import nominal
from . import rect_elbow_delivery as base
from .release import run_release


VERSION = '0.18.0'
STEPS = (*base.STEPS[:2],('root','root',dict(C=80.,n=8,R0=120.),[2,2,3,2]))


def verify_delivery(report):
    base.verify_delivery(report,VERSION,PolygonElbow(),nominal,STEPS)


def trial(app,folder,library,driver):
    return base.trial(app,folder,library,driver,PolygonElbow(),nominal,STEPS)


def run(driver=None):
    return run_release(VERSION,'I273',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
