"""Explicit assembly trials. Require permission and an empty KOMPAS v24 session."""
import json
import os
import sys
from uuid import uuid4

from razvertka.elements.transition_02.geometry import solve
from razvertka.kompas_v24.session import connect
from ruled_lap_v24 import WindowsCom
from tests.duck_cases import nominal
from .duck_probe import RUNS, check_session, guard_path, launch, run_d01, verify_d01


def write_report(folder, report):
    """A resume marker may only refer to a complete report. Never overwrite one."""
    final = guard_path(folder, folder/'report.json')
    temp = guard_path(folder, folder/(uuid4().hex+'.tmp'))
    stream = temp.open('x', encoding='utf-8')
    try:
        with stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == 'nt':
            temp.rename(final)
        else:
            os.link(temp, final)
    finally:
        temp.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    if argv == ['D08']:
        from .duck_delivery import run
        return run()
    if argv == ['D07']:
        from .duck_acceptance import run_d07
        return run_d07()
    if argv == ['D06']:
        from .duck_d06 import run_d06
        return run_d06()
    if argv == ['D05']:
        from .duck_d05 import run_d05
        return run_d05()
    if argv == ['D04']:
        from .duck_d04 import run_d04
        return run_d04()
    if argv == ['D03']:
        from .duck_d03 import run_d03
        return run_d03()
    if argv == ['D02']:
        from .duck_d02 import run_d02
        return run_d02()
    if argv != ['D01']:
        print("Запуск: python -m probes.v24.duck_trial D01, D02, D03, D04, D05, D06, D07 или D08", file=sys.stderr)
        return 2
    folder = None
    try:
        app = WindowsCom().attach()
        check_session(app)
        layout = solve(nominal())
        with connect(launch(app)) as lease:
            RUNS.mkdir(parents=True, exist_ok=True)
            candidate = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
            candidate.mkdir()
            folder = candidate
            print(folder, flush=True)
            report = run_d01(app, folder, layout)
            lease.assert_current()
            check_session(app)
            verify_d01(report)
    except Exception as exc:
        print('FAIL D01', repr(exc), file=sys.stderr)
        if folder is not None:
            write_report(folder, {'error': repr(exc)})
        return 1
    write_report(folder, report)
    print('PASS D01', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
