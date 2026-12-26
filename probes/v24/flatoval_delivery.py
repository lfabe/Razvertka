"""Create the default flat oval, reopen, change L to 7 mm, reopen and measure."""
from razvertka.elements.shaped_flatoval.adapter import FlatOvalPipe
from tests.test_flatoval_readback import nominal
from .section_delivery import run_section, verify_section


VERSION = '0.16.0'
EXPECTED = ((nominal(),False), (nominal(L=7.),False))


def verify_delivery(report):
    verify_section(report,VERSION,FlatOvalPipe(),EXPECTED)


def run(driver=None):
    return run_section(VERSION,'I233',FlatOvalPipe(),EXPECTED,driver)


if __name__=='__main__':
    raise SystemExit(run())
