"""D03 exercises the production creation transaction in a disposable v24 session."""
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.composite.create import create
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24.kit_backend import KitBackend
from razvertka.kompas_v24.kit_session import KitSession
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.session import connect
from ruled_lap_v24 import WindowsCom
from tests.duck_cases import nominal
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


class TrialBackend(KitBackend):
    def __init__(self, lease, *, interrupt=False):
        super().__init__(KitSession(lease, read_envelope=read_envelope))
        self.interrupt = interrupt
        self.order = []

    def close(self, role):
        super().close(role)
        self.order.append(role)
        print('saved and closed', role)
        if self.interrupt and len(self.order) == 2:
            raise RuntimeError('D03 after second member')


def _expect(backend, parent, code):
    try:
        create(backend, Duck(), nominal(), parent, 'Утка')
    except KitError as exc:
        require(exc.code == code, f'Ожидался {code}, получен {exc.code}: {exc}')
        if code == 'INCOMPLETE':
            require('D03 after second member' in str(exc), 'Не достигнута точка прерывания')
        print('refused', code)
        return
    raise ValueError('Не получен отказ ' + code)


def _hashes(run, folder):
    return {path.name: digest(guard_path(run, path)) for path in folder.iterdir()}


def _create(run, lease, parent, inputs):
    backend = TrialBackend(lease)
    root = create(backend, Duck(), inputs, parent, 'Утка')
    folder = guard_path(run, parent/'Утка')
    path = folder/'Утка.a3d'
    require(backend.order == ['left', 'middle', 'right', 'root'], 'Порядок сохранений')
    require(dict(root.inputs) == inputs and root.revision == 1 and backend.warnings, 'Параметры сборки')
    names = {path.name, *(f'Утка — {s}.m3d' for s in Duck().suffixes().values())}
    require(names <= {p.name for p in folder.iterdir()} and pending(folder) is None,
            'В папке должны остаться только четыре документа')
    require(lease._app.EnableTaskAccess and lease._app.Documents.Count == 1, 'Состояние приложения')
    # Check the user-visible result before closing the one verified test window.
    kit = backend.session
    with kit.exclusive(folder):
        h = kit.activate('root')
        require(h.expected_path == path and read_envelope(h.document) == root, 'Вкладка сборки')
        kit.close(h)
    check_session(lease._app)
    lease.assert_current()
    hashes = _hashes(run, folder)
    require(hashes.keys() == names, 'Состав после закрытия')
    return dict(instances=[root.instance, *(l.instance for l in root.links)],
                warnings=backend.warnings, hashes=hashes, order=backend.order)


def run_d03():
    app = WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        RUNS.mkdir(parents=True, exist_ok=True)
        run = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
        run.mkdir()
        print(run)
        report = dict(version=list(app.GetSystemVersion()[1:]))
        try:
            _expect(TrialBackend(lease), None, 'CANCELLED')
            require(not any(run.iterdir()), 'Отмена создала файлы')
            check_session(app)
            report['cancelled'] = True
            for name, inputs in [('first', nominal()),
                                 ('second', dict(nominal(), D=196., basis='inner', L2=200., B2=270.))]:
                print('create', name)
                parent = guard_path(run, run/name)
                parent.mkdir()
                report[name] = _create(run, lease, parent, inputs)
            uuids = set(report['first']['instances'] + report['second']['instances'])
            require(len(uuids) == 8, 'Повтор UUID между комплектами')
            _expect(TrialBackend(lease), run/'first', 'EXISTS')
            check_session(app)
            report['occupied'] = True
            parent = guard_path(run, run/'interrupt')
            parent.mkdir()
            _expect(TrialBackend(lease, interrupt=True), parent, 'INCOMPLETE')
            folder = guard_path(run, parent/'Утка')
            j = pending(folder)
            require(j and j.phase == 'incomplete' and set(j.created) == {'left', 'middle'}
                    and set(folder.iterdir()) == {j.path, *j.created.values()}
                    and all(digest(p) == j.saved_hashes[r] for r, p in j.created.items()),
                    'Не изолирован частичный комплект')
            report['interrupted'] = dict(phase=j.phase, saved=j.saved_hashes)
            for name in ('first', 'second'):
                require(_hashes(run, run/name/'Утка') == report[name]['hashes'],
                        'Изменились файлы ' + name)
            require(application_catalog().kind(Duck.key) == 'composite', 'Нет «Утки» в каталоге')
            lease.assert_current()
            check_session(app)
            require(app.EnableTaskAccess, 'Не возвращён ввод')
        except Exception as exc:
            write_report(run, dict(report, error=repr(exc)))
            raise
        write_report(run, report)
        print('PASS D03')
        return 0
