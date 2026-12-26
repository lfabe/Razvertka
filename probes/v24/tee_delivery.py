"""D251 and I251. Installed commands and native measurements on the same kit."""
from razvertka.elements.tee_01.adapter import Tee1
from razvertka.kompas_v24.session import connect
from tests.tee_cases import tee1, changed
from .duck_probe import launch, require
from .tee_trial import measure, paths, verify_row
from .release import command, connected, run_release, verify_package


VERSION = '0.21.0'
STEPS = (('created',None,{},[1,1,1]),
         ('seam','leg2',dict(B2=120.),[1,2,1]),
         ('root','root',changed(),[2,3,2]))


def verify_delivery(report,version=VERSION,element=Tee1(),initial=tee1, steps=STEPS):
    try:
        verify_package(report, version)
        evidence = report['installed_rtw']
        original = evidence['created']
        expected = initial()
        for n, (step, role, changes, local) in enumerate(steps, 1):
            expected.update(changes)
            row = evidence[step]
            verify_row(row,element,expected,n,role or 'root',local,original)
            require(row['paths']==4,'Не все пути комплекта')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f'Не хватает данных тройника {exc}') from exc


def trial(app, folder, library, driver, element=Tee1(), initial=tee1, steps=STEPS):
    folder.mkdir()
    files = paths(folder,element,element.title)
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
    return run_release(VERSION, 'I251', trial, verify_delivery, driver)


if __name__ == '__main__':
    raise SystemExit(run())
