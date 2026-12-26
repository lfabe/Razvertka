"""Installed commands for the round-base transition in ID 223."""
from razvertka.elements.transition_round_rect.adapter import Transition2
from .section_delivery import run_section,verify_section
from .transition_delivery import measure,verify_rows


VERSION = '0.20.0'
INITIAL = dict(basis='outer',**vars(Transition2.defaults))
CASES = ((INITIAL,False),
         (dict(INITIAL,A=260.,B=210.,D=400.,R=68.,X=-20.,Y=15.,H=420.,F=138.,s=1.5,L=7.),True))


def verify(report):
    verify_section(report,VERSION,Transition2(),CASES,verify_rows=verify_rows)


def run(driver=None):
    return run_section(VERSION,'I223',Transition2(),CASES,driver,measure=measure,verify_rows=verify_rows)


if __name__=='__main__':
    raise SystemExit(run())
