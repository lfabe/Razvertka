"""Open the installed hexagon, change to four sides with L=7 mm and reopen."""
from razvertka.elements.shaped_polygon.adapter import PolygonPipe
from tests.test_polygon_readback import nominal
from .section_delivery import run_section, verify_section


VERSION = '0.15.0'
EXPECTED = ((nominal(),False), (nominal(L=7.,n=4),False))


def verify_delivery(report):
    verify_section(report,VERSION,PolygonPipe(),EXPECTED)


def run(driver=None):
    return run_section(VERSION,'I232',PolygonPipe(),EXPECTED,driver)


if __name__=='__main__':
    raise SystemExit(run())
