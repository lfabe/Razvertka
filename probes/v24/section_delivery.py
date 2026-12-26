"""Acceptance via the installed RTW for single-document profiled pipes."""
from pathlib import Path

from razvertka import workflow
from razvertka.kompas_v24.session import connect
from .duck_acceptance import _hash
from .duck_forms import opened
from .duck_probe import check_session, digest, guard_path, launch, require
from .release import _observe, connected, data_dir, run_release, verify_package
from .section_trial import _save, measure, verify_rows


def verify_section(report, version, element, cases, *, verify_rows=verify_rows):
    try:
        verify_package(report,version)
        data = report['installed_rtw']
        require(data['status']==['CREATED','UPDATED'] and _hash(data['sha256']),
                'Команды или контрольная сумма детали')
        rows = data['rows']
        verify_rows(rows,element,cases)
        verify_rows([rows[0],data['reopened']],element,cases)
    except (TypeError,AttributeError,KeyError) as exc:
        raise ValueError(f'Неполный протокол команд {exc}') from exc


def _invoke(lib, path, editing, driver):
    mode = 'edit' if editing else 'create'
    print(mode,path,flush=True)
    logs = data_dir()/'logs'
    prior = set(logs.glob('*.jsonl'))
    require(lib.Execute(2 if editing else 1,None,False),'Отказ библиотеки')
    if driver:
        driver(Path(lib.PathName),path,mode,logs,prior)
    entry = _observe(logs,prior,mode)
    require(entry['status']==('UPDATED' if editing else 'CREATED'),str(entry))
    return entry


def run_section(version, case, element, cases, driver, *, measure=measure, verify_rows=verify_rows):
    def trial(app, folder, library, driver):
        check_session(app)
        folder.mkdir()
        path = guard_path(folder, folder/'Патрубок.m3d')
        require(not path.exists(), 'Имя существует')
        with connected(app,library) as lib:
            first = _invoke(lib,path,False,driver)
            doc = app.ActiveDocument
            require(app.Documents.Count==1 and doc and not doc.PathName, 'Ожидалась новая деталь')
            with connect(launch(app,doc)) as session:
                created = workflow.inspect(session)
                require(created.record.instance==first['nonce'] and created.record.element==element.key,
                        'Не подтверждена новая модель установленного помощника')
                rows = [measure(session,created)]
                verify_rows(rows,element,cases[:1])
                _save(session,path,new=True)
                session.assert_current()
                require(Path(doc.PathName)==path and not doc.Changed and doc.Close(0),
                        'Не закрыта новая тестовая деталь')
            sha = digest(path)
            with opened(app,path,discard=True) as doc:
                second = _invoke(lib,path,True,driver)
                require(app.Documents.Count==1 and app.ActiveDocument.Reference==doc.Reference and
                        Path(doc.PathName)==path and sha==digest(path),'Неожиданная запись или замена документа')
                with connect(launch(app,doc)) as session:
                    edited = workflow.inspect(session)
                    rows.append(measure(session,edited))
                    verify_rows(rows,element,cases)
                    _save(session,path)
            sha = digest(path)
            with opened(app,path,discard=True) as doc, connect(launch(app,doc)) as session:
                result = workflow.inspect(session)
                require(result.record==edited.record, 'Изменилась запись детали')
                reopened = measure(session,result)
            require(digest(path)==sha,'Изменилась сохранённая деталь')
        check_session(app)
        return dict(status=[first['status'],second['status']],rows=rows,reopened=reopened,sha256=sha)

    def verify(report):
        verify_section(report,version,element,cases,verify_rows=verify_rows)

    return run_release(version,case,trial,verify,driver)
