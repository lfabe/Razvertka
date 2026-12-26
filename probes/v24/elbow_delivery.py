"""Installed, interactive RTW validation for the first segmented elbow."""
from razvertka.elements.elbow_01.adapter import Elbow
from razvertka.elements.elbow_01.geometry import roles
from razvertka.kompas_v24.session import connect
from tests.elbow_cases import nominal
from .duck_probe import guard_path, launch, require
from .elbow_trial import measure, paths, verify_row
from .release import command, connected, run_release, verify_package


VERSION = '0.13.0'
STEPS = (('created', None, {}, [1,1,1,1]),
         ('seam', 'sector02', dict(B3=143.), [1,1,2,1]),
         ('root', 'root', dict(A=80.), [2,2,3,2]))


def verify_delivery(report):
    try:
        verify_package(report, VERSION)
        evidence = report['installed_rtw']
        original = evidence['created']
        expected = nominal()
        for n, (step, role, changes, local) in enumerate(STEPS, 1):
            expected.update(changes)
            row = evidence[step]
            verify_row(row, expected, n, role or 'root', local)
            require(row['paths']==5 and set(row['operations'])==set(roles(2))
                    and all(row['operations'].values()) and all(
                        row[k]==original[k] for k in ('instances','occurrences','operations')),
                    'Неполный журнал или изменена связь звена 271')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f'Не хватает данных 271 {exc}') from exc


def trial(app, folder, library, driver):
    folder.mkdir()
    files = paths(guard_path(folder, folder/Elbow.title), 2, Elbow.title)
    evidence = {}
    expected = nominal()
    with connected(app, library) as lib:
        for n, (step, role, change, local) in enumerate(STEPS, 1):
            expected.update(change)
            status, count, active = command(app, lib, files, role, 'UPDATED' if role else 'CREATED', driver)
            with connect(launch(app)):
                row = measure(app, files, dict(code=status, paths=count, active=active))
            verify_row(row, expected, n, role or 'root', local)
            evidence[step] = row
    return evidence


def run(driver=None):
    return run_release(VERSION, 'I271', trial, verify_delivery, driver)


if __name__ == '__main__':
    raise SystemExit(run())
