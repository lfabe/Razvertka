"""D08 operator trial for the published 0.12.0 kit."""
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24.session import connect
from .duck_acceptance import _dimensions, _files as verify_hashes, _near
from .duck_d05 import _break_edit, _files, _hashes
from .duck_inspect import _window
from .duck_probe import launch, require
from .release import command, connected, run_release, verify_package
from tests.duck_cases import nominal

VERSION = '0.12.0'


def verify_delivery(report):
    try:
        verify_package(report, VERSION)
        for name in ('local','installed_rtw'):
            r = report[name]
            verify_hashes(r['before'])
            require(r['active']==['root','middle','root'] and r['paths']==[4]*4
                    and r['commands']==['CREATED','UPDATED','UPDATED','RECOVERED']
                    and (r['created'],r['seam'],r['root'],r['restored'])==(1,2,3,3)
                    and _near(r['angle'],123) and _near(r['height'],325)
                    and r['before']==r['after'], f'Ошибка D08 {name}')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f'Не хватает данных D08 {exc}') from exc


def _read(app, files, inputs):
    with connect(launch(app)), _window(app, files, 'root') as backend:
        snap = capture(backend, Duck())
        require(not snap.changes and not snap.conflicts and not snap.movements, 'Ошибка чтения D08')
        _dimensions(snap.actual, inputs, 'D08')
        return snap


def trial(app, folder, library, driver):
    folder.mkdir()
    files = _files(folder/'Утка')
    data = dict(commands=[], paths=[], active=[])
    inputs = nominal()
    with connected(app, library) as lib:
        for step, role, change in [('created',None,{}), ('seam','middle',dict(B2=123.)),
                                   ('root','root',dict(H=325.)), ('restored','right',{})]:
            if step=='restored':
                data['before'] = _hashes(files)
                with connect(launch(app)):
                    _break_edit(app, files, 'middle')
                require(pending(files['root'].parent) and _hashes(files)!=data['before'],
                        'Не достигнуто прерывание записи')
            inputs.update(change)
            expected = 'CREATED' if not role else 'RECOVERED' if step=='restored' else 'UPDATED'
            status,count,active = command(app, lib, files, role, expected, driver)
            data['commands'].append(status)
            data['paths'].append(count)
            if step!='restored':
                data['active'].append(active)
            snap = _read(app, files, inputs)
            data[step] = snap.root.revision
            if step=='created':
                identity = snap.root.instance
            require(identity==snap.root.instance, 'Сменился экземпляр')
            print(status, step, snap.root.revision, dict(snap.actual), flush=True)
        data.update(after=_hashes(files), angle=snap.actual['B2'], height=snap.actual['H'])
    return data


def run(driver=None):
    return run_release(VERSION, 'D222', trial, verify_delivery, driver, local=True)
