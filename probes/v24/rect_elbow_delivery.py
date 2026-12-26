"""Installed, interactive RTW validation for the rectangular segmented elbow."""
from razvertka.elements.elbow_02.adapter import RectElbow
from razvertka.kompas_v24.session import connect
from tests.section_elbow_cases import nominal
from .duck_probe import guard_path, launch, require
from .elbow_trial import paths
from .section_elbow_trial import measure, verify_row
from .release import command, connected, run_release, verify_package


VERSION = '0.17.0'
STEPS = (('created', None, {}, [1,1,1,1]),
         ('seam', 'sector02', dict(P3=17.), [1,1,2,1]),
         ('root', 'root', dict(C=80.), [2,2,3,2]))


def verify_delivery(report,version=VERSION,element=RectElbow(),initial=nominal, steps=STEPS):
    try:
        verify_package(report, version)
        evidence = report['installed_rtw']
        original = evidence['created']
        expected = initial()
        for n, (step, role, changes, local) in enumerate(steps, 1):
            expected.update(changes)
            row = evidence[step]
            verify_row(row,element,expected,n,role or 'root',local,original)
            require(row['paths']==5,'Не все пути комплекта')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f'Не хватает данных отвода {exc}') from exc


def trial(app, folder, library, driver, element=RectElbow(), initial=nominal, steps=STEPS):
    folder.mkdir()
    files = paths(guard_path(folder, folder/element.title), 2, element.title)
    evidence = {}
    expected = initial()
    with connected(app, library) as lib:
        for n, (step, role, change, local) in enumerate(steps, 1):
            expected.update(change)
            status, count, active = command(app, lib, files, role, 'UPDATED' if role else 'CREATED', driver)
            with connect(launch(app)):
                row = measure(app,files,element,dict(code=status, paths=count, active=active))
            verify_row(row,element,expected,n,role or 'root',local,evidence.get('created',row))
            evidence[step] = row
    return evidence


def run(driver=None):
    return run_release(VERSION, 'I272', trial, verify_delivery, driver)


if __name__ == '__main__':
    raise SystemExit(run())
