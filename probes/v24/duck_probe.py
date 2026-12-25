"""D01 only. Disposable KOMPAS assemblies, never a production document format."""
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from uuid import UUID, uuid4

import ruled_lap_v24 as cad
from razvertka import workflow
from razvertka.catalog import application_catalog
from razvertka.composite.model import Layout
from razvertka.kompas_v24.session import Launch, connect, _active_frame, _Windows
from ruled_lap_v24 import WindowsCom


ROLES = ('left', 'middle', 'right')
NAMES = dict(left='Левое.m3d', middle='Среднее.m3d', right='Правое.m3d', root='Утка.a3d')
RUNS = Path(__file__).resolve().parents[2]/'build'/'stage1'/'runs'
STORE = 'RazvertkaD01'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_session(app):
    ok, major, *_ = app.GetSystemVersion()
    require(ok and major == 24 and app.Documents.Count == 0,
            "D01 требует КОМПАС v24 без открытых документов.")


def guard_path(run, path):
    root = run.resolve(strict=True)
    actual = path.resolve()
    require(root == run.absolute() and actual != root
            and actual.is_relative_to(root) and actual == path.absolute(),
            f"Выход за каталог D01 или перенаправление пути {path}")
    require(not actual.is_file() or actual.stat().st_nlink == 1, f"Есть другие ссылки на {path}")
    return actual


def require_folded(role, unfolded, changed):
    require(not unfolded, f"Сверните звено «{NAMES[role]}» и сохраните его перед изменением комплекта.")
    require(not changed, f"Есть несохранённые изменения в {NAMES[role]}")


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def checksums(run, folder):
    return {role: digest(guard_path(run, folder/name)) for role, name in NAMES.items()}


def duplicate(run, source, target):
    guard_path(run, target).mkdir()
    for name in NAMES.values():
        with guard_path(run, source/name).open('rb') as src, guard_path(run, target/name).open('xb') as dst:
            shutil.copyfileobj(src, dst)
    require(checksums(run, source) == checksums(run, target), "Копия не совпала")


def restore(run, work, backup, original, modified):
    require(checksums(run, backup) == original and checksums(run, work) == modified,
            "До восстановления изменился комплект или резерв")
    staged = run/('restore-'+uuid4().hex)
    duplicate(run, backup, staged)
    require(checksums(run, staged) == original, "Не подтверждены байты для восстановления")
    for role, name in NAMES.items():
        src, dst = guard_path(run, staged/name), guard_path(run, work/name)
        require(digest(src) == original[role] and digest(dst) == modified[role],
                "Неизвестное содержимое при восстановлении")
        src.replace(dst)
    require(checksums(run, work) == checksums(run, backup) == original, "Не восстановлен комплект")


def verify_d01(report: dict) -> None:
    for flag in ('external', 'same_ids', 'placements', 'assembly_record', 'flat_isolated',
                 'unlocked', 'restore_verified', 'clean_exit', 'moved'):
        require(report.get(flag) is True, f"Не подтверждено {flag}")
    version = report.get('version')
    require(isinstance(version, list) and version[:1] == [24], "Нет версии v24")
    for key in ('instances', 'ids', 'flat', 'original', 'modified', 'restored'):
        fields = NAMES if key in ('original', 'modified', 'restored') else ROLES
        values = report.get(key)
        require(isinstance(values, dict) and set(values) == set(fields), f"Нет данных {key}")
        require(all(isinstance(x, str) and x.strip() for x in values.values()), key)
        if key in ('instances', 'ids'):
            require(len(set(values.values())) == 3, f"Совпадение {key}")
        if fields is NAMES:
            require(all(re.fullmatch('[a-f0-9]{64}', v) for v in values.values()), key)
    require(all(str(UUID(v)) == v for v in report['instances'].values()), "UUID звеньев")
    require(set(report['flat'].values()) <= {'guarded', 'independent'}, "Развёртка звеньев")
    require({r for r in NAMES if report['original'][r] != report['modified'][r]} == {'middle'},
            "Изменено не только среднее звено или нет изменения")
    require(report['restored'] == report['original'], "Файлы отличаются от исходных")
    error = report.get('max_error_mm')
    require(type(error) in (int, float) and 0 <= error <= .001, "Размещение вне допуска")


def launch(app, doc=None):
    import win32process
    hwnd = app.MainWindowHandle
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    return Launch('edit' if doc else 'create', pid, hwnd, _active_frame(doc) if doc else 0,
                  uuid4(), doc.Reference if doc else 0)


class _BorrowedApp(_Windows):
    """The outer command owns the mutex and STA for the whole trial."""
    def __init__(self, app):
        self.app = app

    def acquire(self, pid):
        require(self.owner(self.app.MainWindowHandle) == pid, "Другой процесс")

    def attach(self):
        return self.app

    def release(self):
        pass


class Trial:
    def __init__(self, app, run, layout):
        check_session(app)
        require(run.parent == RUNS and re.fullmatch(r'D222-[0-9a-f]{32}', run.name)
                and not any(run.iterdir()), "Ожидался новый пустой каталог D01")
        guard_path(RUNS, run)
        require(tuple(m.role for m in layout.members) == ROLES, "Состав Утки")
        self.app, self.run, self.layout = app, run, layout
        self.com = WindowsCom()
        self.q = self.com.query
        self.report = dict(version=list(app.GetSystemVersion()[1:]), ids={}, instances={},
                           max_error_mm=0., flat={}, observations={}, assemblies={}, updates={})

    def path(self, folder, role):
        return guard_path(self.run, folder/NAMES[role])

    def current(self, doc, path, *, new=False):
        active = self.app.ActiveDocument
        require(doc is not None and self.app.Documents.Count == 1 and active is not None
                and active.Reference == doc.Reference, "Изменился активный документ")
        require((new and not doc.PathName) or (doc.PathName and Path(doc.PathName) == path),
                "Изменился путь документа")
        guard_path(self.run, path)

    def close(self, doc, path, *, new=False):
        self.current(doc, path, new=new)
        doc.Close(0)
        check_session(self.app)

    @contextmanager
    def document(self, folder, role, *, new=False):
        check_session(self.app)
        path = self.path(folder, role)
        require(not path.exists() if new else path.is_file(), f"Путь документа {path}")
        kind = 5 if role == 'root' else 4
        docs = self.app.Documents
        doc = docs.Add(kind, True) if new else docs.Open(str(path), True, False)
        self.current(doc, path, new=new)
        try:
            require(doc.DocumentType == kind and not doc.ReadOnly, "Тип или доступность документа")
            yield doc
        finally:
            self.close(doc, path, new=new)

    def session(self, doc=None):
        return connect(launch(self.app, doc), backend=_BorrowedApp(self.app))

    def save_new(self, doc, path):
        self.current(doc, path, new=True)
        require(not doc.PathName and not path.exists(), f"Файл уже существует {path}")
        doc.SaveAs(str(path))
        self.current(doc, path)
        require(path.is_file() and not doc.Changed, f"Не сохранён {path}")

    def parts(self, folder):
        for member in self.layout.members:
            check_session(self.app)
            path = self.path(folder, member.role)
            print("create", path.name, flush=True)
            with self.session() as session:
                try:
                    snap = workflow.create(session, member.key, dict(member.inputs), False)
                    session.assert_current()
                    self.save_new(session.document, path)
                    self.report['instances'][member.role] = snap.record.instance
                finally:
                    if session.document is not None:
                        self.close(session.document, path, new=True)

    def released(self, folder):
        """Probe exclusive read/write access without writing or truncating anything."""
        import win32con
        import win32file
        check_session(self.app)
        for role in NAMES:
            handle = win32file.CreateFile(str(self.path(folder, role)),
                                          win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                          0, None, win32con.OPEN_EXISTING, 0, None)
            handle.Close()
        return checksums(self.run, folder)

    def assemble(self, folder):
        with self.document(folder, 'root', new=True) as doc:
            native = self.q(doc, 'IKompasDocument3D')
            top = native.TopPart
            ids = self.q(doc, 'IKompasDocument1')
            for member in self.layout.members:
                role, v = member.role, member.pose
                part = top.Parts.AddFromFile(str(self.path(folder, role)), True, True)
                require(part is not None, f"Не вставлено звено {role}")
                matrix = (*v.x, 0., *v.y, 0., *v.z, 0., *v.origin, 1.)
                data = self.com.client.VARIANT(self.com.pc.VT_ARRAY | self.com.pc.VT_R8, matrix)
                require(part.Placement.InitByMatrix3D(data), f"Матрица {role}")
                # In v24 the return value alone does not establish the final placement.
                self.report['updates'][role] = part.UpdatePlacement(True)
                part.Fixed = True
                self.report['ids'][role] = ids.GetObjectId(part, top)
            require(native.RebuildDocument(), "Перестроение сборки")
            group = doc.UserDataStoragesMng.Item(top)
            if group is None:
                group = doc.UserDataStoragesMng.Add(top)
            self.control = json.dumps({k: self.report[k] for k in ('ids', 'instances')})
            require(group.Add(STORE).AddObject('', self.control, 'check') >= 0, "Запись в сборке")
            self.save_new(doc, self.path(folder, 'root'))

    def check_pose(self, part, member):
        placement = part.Placement
        origin = cad.coords(placement.GetOrigin())
        axes = [cad.coords(placement.GetVector(i)) for i in (71, 72, 73)]
        # Compare the origin and the tips of three orthogonal L3-long arms in mm.
        v, length = member.pose, self.layout.inputs['L3']
        errors = [math.dist(v.origin, origin)]
        for axis, expected in zip(axes, (v.x, v.y, v.z)):
            errors.append(math.dist([o+length*d for o, d in zip(origin, axis)],
                                    [o+length*d for o, d in zip(v.origin, expected)]))
        require(all(x <= .001 for x in errors), f"Размещение {member.role}: {errors}")
        self.report['max_error_mm'] = max(self.report['max_error_mm'], *errors)

    def unfold(self, part):
        return self.q(part, 'ISheetMetalContainer').SheetMetalBendUnfoldParameters

    def inspect_assembly(self, folder, label, *, flat_role=None):
        print("assembly", label, flush=True)
        before = self.released(folder)
        observation = dict(paths={}, cylinders={}, unfolded={})
        with self.document(folder, 'root') as doc:
            native = self.q(doc, 'IKompasDocument3D')
            observation['dirty_on_open'] = doc.Changed
            require(native.RebuildDocument(), "Не пересчитана сборка")
            observation['dirty_after_rebuild'] = doc.Changed
            top = native.TopPart
            ids = self.q(doc, 'IKompasDocument1')
            key, value, index = doc.UserDataStoragesMng.Item(top).Item(STORE).GetObject('check')
            require(index >= 0 and key == 'check' and value == self.control, "Подмена записи сборки")
            require(top.Parts.Count == 3, "Состав сборки")
            remaining = {top.Parts.Part(i).Reference for i in range(3)}
            for member in self.layout.members:
                role = member.role
                saved_id = self.report['ids'][role]
                obj = ids.FindObjectById(saved_id, top)
                require(obj is not None, f"Нет ID вхождения {role}")
                part = self.q(obj, 'IPart7')
                require(part.Reference in remaining and ids.GetObjectId(part, top) == saved_id,
                        f"Не подтверждено вхождение {role}")
                remaining.remove(part.Reference)
                path = guard_path(self.run, Path(part.FileName))
                require(not part.IsLocal and path == self.path(folder, role), f"Ссылка {role}: {path}")
                observation['paths'][role] = str(path.relative_to(self.run))
                feature = self.q(part, 'IFeature7')
                require(part.Fixed and feature.Valid, f"Фиксация или состояние звена {role}")
                self.check_pose(part, member)
                faces = cad.model_objects(self.com, feature, 6, "IFace")
                count = sum(bool(f.IsCylinder) for f in faces)
                flat = self.unfold(part).Unfold
                observation['cylinders'][role] = count
                observation['unfolded'][role] = flat
                require((flat and count == 0) if role == flat_role else (not flat and count == 8),
                        f"Неожиданное состояние {role}: {flat}, цилиндрических граней {count}")
        require(self.released(folder) == before, f"Файлы изменились при проверке {label}")
        self.report['assemblies'][label] = observation

    def measured(self, session, member, inputs):
        role = member.role
        top = self.q(session.document, 'IKompasDocument3D').TopPart
        require_folded(role, self.unfold(top).Unfold, session.document.Changed)
        snap = workflow.inspect(session)
        require(snap.record.instance == self.report['instances'][role]
                and snap.record.element == member.key, f"Принадлежность {role}")
        actual = snap.measurement
        require_folded(role, actual.unfolded, session.document.Changed)
        require(actual.complete and not actual.changes
                and snap.element.matches(actual, snap.element.prepare(inputs)), f"Размеры {role}")
        return snap

    def check_members(self, folder, label, edited=False):
        angles = {}
        for member in self.layout.members:
            role = member.role
            inputs = dict(member.inputs)
            if edited and role == 'middle':
                inputs['B'] = 42.
            with self.document(folder, role) as doc, self.session(doc) as session:
                angles[role] = self.measured(session, member, inputs).measurement.B
        self.report.setdefault('angles', {})[label] = angles

    def check_flat(self, top, member):
        element = application_catalog().get(member.key)
        require(self.unfold(top).Unfold, "Ожидалась развёртка")
        cad.check_flat(self.com, self.q(top, 'IFeature7'), 4,
                       element.prepare(dict(member.inputs)).geometry)

    def refused(self, session, member):
        try:
            self.measured(session, member, dict(member.inputs))
        except ValueError as exc:
            require('Сверните' in str(exc), "Нет указания свернуть звено")
            return str(exc)
        raise ValueError(f"Разрешено изменение плоского звена {member.role}")

    def flat_copy(self, source, member):
        role = member.role
        folder = self.run/('Развёртка-'+role)
        original = self.released(source)
        duplicate(self.run, source, folder)
        obs = self.report['observations'][role] = {}
        for save in (False, True):
            with self.document(folder, role) as doc, self.session(doc) as session:
                self.measured(session, member, dict(member.inputs))
                top = self.q(doc, 'IKompasDocument3D').TopPart
                self.unfold(top).Unfold = True
                self.check_flat(top, member)
                obs['dirty_on_toggle'] = doc.Changed
                obs['unsaved_refusal'] = self.refused(session, member)
                if save:
                    # Simulate a user saving a flat part, only on the disposable copy.
                    self.current(doc, self.path(folder, role))
                    doc.Save()
                    require(not doc.Changed, "Не сохранена плоская копия")
            if not save:
                require(self.released(folder) == original, "Несохранённая развёртка попала на диск")
                self.inspect_assembly(folder, 'discard-'+role)
        saved = self.released(folder)
        require({r for r in NAMES if original[r] != saved[r]} == {role}, "Изменились другие файлы")
        with self.document(folder, role) as doc, self.session(doc) as session:
            self.check_flat(self.q(doc, 'IKompasDocument3D').TopPart, member)
            obs['dirty_on_reopen'] = doc.Changed
            obs['saved_refusal'] = self.refused(session, member)
        self.inspect_assembly(folder, 'saved-'+role, flat_role=role)
        require(self.released(folder) == saved and self.released(source) == original,
                "Нарушена изоляция копии")
        self.report['flat'][role] = 'guarded'

    def recovery(self, work):
        backup = self.run/'Резерв'
        original = self.report['original'] = self.released(work)
        duplicate(self.run, work, backup)
        self.check_members(work, 'before')
        require(self.released(work) == self.released(backup) == original, "Изменился исходный комплект")
        member = self.layout.members[1]
        with self.document(work, 'middle') as doc, self.session(doc) as session:
            session.expected_path = self.path(work, 'middle')
            snap = self.measured(session, member, dict(member.inputs))
            workflow.edit(session, snap, dict(member.inputs, B=42.), False)
            self.current(doc, session.expected_path)
            doc.Save()
            require(not doc.Changed, "Не сохранён новый угол")
        modified = self.report['modified'] = self.released(work)
        require({r for r in NAMES if original[r] != modified[r]} == {'middle'},
                "Ожидалось изменение только среднего звена")
        self.check_members(work, 'edited', edited=True)
        self.inspect_assembly(work, 'edited')
        require(self.released(work) == modified, "Файлы изменились до восстановления")
        restore(self.run, work, backup, original, modified)
        self.check_members(work, 'restored')
        self.inspect_assembly(work, 'restored')
        self.report['restored'] = self.released(work)
        require(self.report['restored'] == self.released(backup) == original,
                "Изменения при повторном открытии")
        self.report['restore_verified'] = True


def run_d01(app, folder: Path, layout: Layout) -> dict:
    trial = Trial(app, folder, layout)
    source = folder/'Сборка'
    source.mkdir()
    trial.parts(source)
    trial.assemble(source)
    baseline = trial.released(source)
    trial.inspect_assembly(source, 'initial')
    copy = folder/'Копия'
    duplicate(folder, source, copy)
    trial.inspect_assembly(copy, 'copied')
    work = guard_path(folder, folder/'Перенос')
    require(not work.exists() and trial.released(source) == baseline, "Каталоги перед переносом")
    guard_path(folder, source).rename(work)
    require(not source.exists() and trial.released(work) == baseline, "Перенос комплекта")
    trial.inspect_assembly(work, 'moved')
    trial.report.update(moved=True, external=True, same_ids=True, placements=True, assembly_record=True)
    for member in layout.members:
        trial.flat_copy(work, member)
    require(trial.released(work) == baseline, "Изменены файлы при опыте с развёрткой")
    trial.report['flat_isolated'] = True
    trial.recovery(work)
    require(trial.released(copy) == baseline, "Изменился контрольный образец")
    check_session(app)
    trial.report.update(unlocked=True, clean_exit=True)
    return trial.report
