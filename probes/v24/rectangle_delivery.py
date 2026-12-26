"""Create the default rectangle, reopen, change L to 7 mm, reopen and measure."""
from razvertka.elements.shaped_rect.adapter import RectangularPipe
from tests.test_rectangular import nominal
from .section_delivery import run_section, verify_section


VERSION = '0.14.0'
EXPECTED = ((nominal(),False), (nominal(L=7.),False))


def verify_delivery(report):
    verify_section(report,VERSION,RectangularPipe(),EXPECTED)


def run(driver=None):
    return run_section(VERSION,'I231',RectangularPipe(),EXPECTED,driver)


if __name__=='__main__':
    raise SystemExit(run())
