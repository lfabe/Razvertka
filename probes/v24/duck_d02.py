"""D02. Integration checks on disposable, linked v24 documents only."""
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import ruled_lap_v24 as cad
from razvertka.composite.model import KitError
from razvertka.composite.records import Child, Root, match
from razvertka.elements.transition_02.geometry import solve
from razvertka.kompas_v24 import assembly
from razvertka.kompas_v24.kit_session import KitSession
from razvertka.kompas_v24.kit_storage import build_member, capture_member, read_envelope, write_envelope
from razvertka.kompas_v24.session import connect
from tests.duck_cases import nominal
from .duck_probe import (NAMES, RUNS, Trial, _BorrowedApp, check_session, duplicate,
                         guard_path, launch, require)
from .duck_trial import write_report


class D02(Trial):
    def files(self, folder):
        return {r: self.path(folder, r) for r in NAMES}

    @contextmanager
    def fresh(self, kit, folder, role):
        path = self.path(folder, role)
        check_session(self.app)
        h = kit.create(role)
        try:
            self.current(h.document, path, new=True)
            yield h
            h.assert_current()
            self.save_new(h.document, path)
            h = kit.accept_created(h, path)
            if role != 'root':
                kit.confirm_source(h)
            kit.close(h)
        finally:
            if self.app.Documents.Count:
                self.close(h.document, path, new=True)
        check_session(self.app)

    def create(self, folder):
        folder.mkdir()
        parent = str(uuid4())
        children = {}
        with self.session() as lease:
            kit = KitSession(lease, read_envelope=read_envelope)
            with kit.exclusive(folder):
                for m in self.layout.members:
                    print('build', m.role)
                    with self.fresh(kit, folder, m.role) as h:
                        record = build_member(h, m, None)
                        child = Child(2, parent, NAMES['root'], m.role, 1, record)
                        write_envelope(h.document, child)
                        children[m.role] = child
                print('place')
                with self.fresh(kit, folder, 'root') as h:
                    links = assembly.place(h, self.layout, self.files(folder), None)
                    root = Root(2, 1, self.layout.key, parent, 1, self.layout.inputs, links)
                    match(root, children)
                    warnings = assembly.verify_joints(h, self.layout)
                    write_envelope(h.document, root)
        return root, warnings

    def reopen(self, folder, root, *, controls=False):
        print('reopen', folder.name)
        counts = []
        files = self.files(folder)
        with self.document(folder, 'root') as doc:
            with connect(launch(self.app, doc), backend=_BorrowedApp(self.app), interactive=True) as session:
                kit = KitSession(session, read_envelope=read_envelope)
                h = kit.bind('root', doc, files['root'])
                with kit.exclusive(folder):
                    for member in self.layout.members:
                        role = member.role
                        child = kit.open(role, files[role])
                        try:
                            snapshot = capture_member(child, kit.confirm_source(child))
                            actual = snapshot.measurement
                            require(actual.complete and not actual.changes and not actual.unfolded and
                                    snapshot.element.matches(actual, snapshot.element.prepare(dict(member.inputs))),
                                    'Не подтверждены размеры ' + role)
                            counts.append(len(snapshot.roles))
                        finally:
                            kit.close(child)
                    require(counts == [4, 7, 4], str(counts))
                    h.assert_current()
                    actual = assembly.inspect_assembly(h, root)
                    errors = [assembly._pose_error(m.pose, actual[m.role].pose, self.layout.inputs['L3'])
                              for m in self.layout.members]
                    warnings = assembly.verify_joints(h, self.layout)
                    if controls:
                        self.displace(h, files, root, warnings)
                    return dict(counts=counts, warnings=warnings, max_error=max(errors),
                                ids={r: o.occurrence for r, o in actual.items()})

    def displace(self, h, files, root, warnings):
        print('move and restore by ID')
        view = assembly._Assembly(h)
        link = root.links[0]
        normal = self.layout.joints[0].normal
        for displacement in (1., .0005):
            shifted = tuple(x+displacement*n for x, n in zip(link.pose.origin, normal))
            with h.borrow_input():
                part = view.find(link, files[link.role])
                view.move(part, replace(link.pose, origin=shifted), link.role)
                require(view.native.RebuildDocument(), 'Не применён сдвиг')
            actual = assembly.inspect_assembly(h, root)
            require(assembly._pose_error(actual[link.role].pose, link.pose, 1.) > displacement*.99,
                    'Сдвиг отсутствует в модели')
            try:
                assembly.verify_joints(h, self.layout)
            except KitError as exc:
                require(('положения' in str(exc)) if displacement == 1. else exc.code == 'PENETRATION',
                        f'Неверная причина отказа {exc}')
                print('refused', exc.code, str(exc))
            else:
                raise ValueError('Сдвиг не обнаружен')
            require(assembly.place(h, self.layout, files, root) == root.links, 'Заменены вхождения')
            require(assembly.verify_joints(h, self.layout) == warnings, 'Не восстановлены стыки')
            require(view.top.Parts.Count == len(root.links), 'Вставлены дополнительные звенья')

    def swapped(self, folder, root):
        print('R1 swapped sources')
        copy = guard_path(self.run, self.run/'swapped')
        copy.mkdir()
        for role, dst in self.files(copy).items():
            src = self.path(folder, {'left': 'right', 'right': 'left'}.get(role, role))
            with dst.open('xb') as f:
                f.write(src.read_bytes())
        sums = self.released(copy)
        with self.document(copy, 'root') as doc:
            require(read_envelope(doc) == root, 'Не подтверждена сборка после копирования')
            top = self.q(doc, 'IKompasDocument3D').TopPart
            ids = self.q(doc, 'IKompasDocument1')
            for link in root.links:
                part = self.q(ids.FindObjectById(link.occurrence, top), 'IPart7')
                require(part.FileName.casefold() == str(self.path(copy, link.role)).casefold(),
                        'Ссылка вне копии')
        for link in (root.links[0], root.links[-1]):
            with self.document(copy, link.role) as doc:
                child = read_envelope(doc)
                require(child.record.instance != link.instance and child.role != link.role, 'Нет подмены')
                try:
                    assembly._identity(root, link, child, NAMES['root'])
                except KitError as exc:
                    require(exc.role == link.role, 'Не определена роль подмены')
                else:
                    raise ValueError('Не выявлена подмена звена')
        require(sums == self.released(copy), 'Изменена копия с подменой')

    def external(self, folder, root):
        print('reference outside the copied folder')
        copy = guard_path(self.run, self.run/'external')
        duplicate(self.run, folder, copy)
        sums = self.released(copy)
        link = root.links[0]
        with self.document(copy, 'root') as doc:
            with connect(launch(self.app, doc), backend=_BorrowedApp(self.app), interactive=True) as session:
                kit = KitSession(session, read_envelope=read_envelope)
                h = kit.bind('root', doc, self.path(copy, 'root'))
                with kit.exclusive(copy):
                    view = assembly._Assembly(h)
                    part = view.find(link, self.path(copy, link.role))
                    path = str(self.path(folder, link.role))
                    with h.borrow_input():
                        part.FileName = path
                        part.Update()
                        require(view.native.RebuildDocument() and part.FileName.casefold() == path.casefold(),
                                'Не задана внешняя ссылка на оригинал')
                    try:
                        assembly.inspect_assembly(h, root)
                    except KitError as exc:
                        require(exc.role == link.role and 'папку' in str(exc), 'Не определён внешний путь')
                    else:
                        raise ValueError('Принята ссылка вне комплекта')
        require(self.released(copy) == sums, 'Изменена копия с внешней ссылкой')

    def flat(self, folder):
        for member in self.layout.members:
            with self.document(folder, member.role) as doc:
                top = self.q(doc, 'IKompasDocument3D').TopPart
                self.unfold(top).Unfold = True
                self.check_flat(top, member)
                self.unfold(top).Unfold = False
                require(not self.unfold(top).Unfold, 'Не свёрнуто звено')


def run_d02():
    app = cad.WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        RUNS.mkdir(parents=True, exist_ok=True)
        run = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
        run.mkdir()
        print(run)
        trial = D02(app, run, solve(nominal()))
        report = {'version': list(app.GetSystemVersion()[1:])}
        try:
            for name, changes in [('nominal', {}), ('equal', dict(L2=200., B2=270.))]:
                folder = guard_path(run, run/name)
                trial.layout = solve(dict(nominal(), **changes))
                root, warnings = trial.create(folder)
                sums = trial.released(folder)
                result = trial.reopen(folder, root, controls=name == 'nominal')
                require(result['warnings'] == warnings and warnings, 'Контроль предупреждений')
                if name == 'nominal':
                    require(all(any(f'Стык {i},' in w for w in warnings) for i in (1, 2)),
                            'Не зарегистрированы оба стыка')
                    trial.flat(folder)
                    trial.external(folder, root)
                    result.update(displacement=True, penetration=True, flat=3, external=True)
                else:
                    trial.swapped(folder, root)
                    result.update(swapped=True)
                    require(all('Стык 1,' in w for w in warnings), 'Ложная ступенька справа')
                require(sums == trial.released(folder), 'Файлы изменились после открытия')
                report[name] = dict(result, unchanged=sums)
                print(name, 'OK', result['max_error'])
            lease.assert_current()
            check_session(app)
        except Exception as exc:
            write_report(run, dict(report, error=repr(exc)))
            raise
        write_report(run, report)
        print('PASS D02')
        return 0
