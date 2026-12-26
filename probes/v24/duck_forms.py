"""Drive the real command forms and inspect only the new D07 sample documents."""
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from unittest.mock import patch

import ruled_lap_v24 as cad
from razvertka.catalog import application_catalog
from razvertka.commands import execute
from razvertka.composite.inspect import capture
from razvertka.elements.cylinder_02 import model as single
from razvertka.elements.cylinder_03 import model as double
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24 import assembly, storage
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.ui.window import Window
from .duck_acceptance import CASES, EDITS
from .duck_d04 import _manual
from .duck_d05 import _files, _hashes
from .duck_inspect import _window
from .duck_probe import ROLES, RUNS, check_session, guard_path, launch, require


def registry():
    catalog = application_catalog()
    require(catalog.kind(Duck.key)=='composite', 'Нет «Утки» в каталоге')
    return catalog


@contextmanager
def opened(app, path, *, discard=False):
    check_session(app)
    guard_path(RUNS, path)
    doc = app.Documents.Open(str(path), True, False)
    try:
        require(Path(doc.PathName) == path and app.ActiveDocument.Reference == doc.Reference,
                'Не открылась тестовая копия')
        yield doc
    finally:
        require(Path(doc.PathName) == path and (discard or not doc.Changed) and doc.Close(0),
                'Не удалось закрыть тестовый документ')
        check_session(app)


def _fill(c, values):
    if 'basis' in values:
        c.basis.set(values['basis'])
    for k,v in values.items():
        if k != 'basis':
            c.fields[k].set(str(v).replace('.', ','))


@contextmanager
def _page(prompt, key):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda _, exc, tb: errors.append(exc)
    window = Window(root, 'edit' if prompt.edit else 'create')
    try:
        reply = Future()
        window.present(prompt, reply)
        if not prompt.edit:
            i = next(i for i,p in enumerate(prompt.pages) if p.key == key)
            window.picker.current(i)
            window.picker.event_generate('<<ComboboxSelected>>')
        root.update()
        require(window.page.key == key and not errors, f'Не открыта форма {key} {errors}')
        yield window, reply
        require(not errors, str(errors))
    finally:
        window.clear()
        root.destroy()
        # Release Tk callbacks and variables on the thread that created them.
        root.report_callback_exception = None


def part_form(prompt, key):
    with _page(prompt, key) as (window, reply):
        native = key!='cone.01'
        require(bool(window.toggle.winfo_ismapped())==native, 'Флажок развёртки')
        if prompt.edit:
            window.controls.fields['L'].set('7,0')
            if native:
                window.toggle.invoke()
        window.root.update()
        require(window.values is not None, window.status['text'])
        window.build.invoke()
        return reply.result(timeout=1)


def _form(prompt, changes, evidence, cancel, invalid):
    with _page(prompt, Duck.key) as (window, reply):
        root, c = window.root, window.controls
        require(not window.toggle.winfo_ismapped(), 'Флажок развёртки сборки')
        fields = [k for k,e in c.entries.items() if not e.instate(['readonly'])]
        buttons = [b for box in window.panel.winfo_children() for b in box.winfo_children()
                   if b.winfo_class() == 'TRadiobutton']
        require(len(buttons)==2 and len({b.instate(['disabled']) for b in buttons})==1,
                'База диаметра')
        if not buttons[0].instate(['disabled']):
            fields.append('basis')
        evidence['editable'] = fields
        require(set(changes) <= set(fields), 'Попытка изменить недоступное поле')
        if invalid is not None:
            for name, bad in [('L3',dict(L3=450)), ('B3',dict(B3=360)), ('short',dict(L1=30,L3=680))]:
                _fill(c, bad)
                root.update()
                require(window.values is None and window.build['state']=='disabled', 'Пропущено '+name)
                invalid[name] = window.status['text']
                _fill(c, changes)
        _fill(c, changes)
        root.update()
        require(window.values is not None, window.status['text'])
        (window.cancel_button if cancel else window.build).invoke()
        return reply.result(timeout=1)


def command(app, parent, role, changes, *, cancel=False, invalid=None):
    check_session(app)
    files = _files(parent/'Утка')
    for path in files.values():
        guard_path(parent, path)
    doc = app.Documents.Open(str(files[role]), True, False) if role else None
    evidence = {}
    def ask(kind, payload):
        if kind == 'form':
            require(payload.edit == bool(role) and not evidence, 'Неожиданная форма')
            return _form(payload, changes, evidence, cancel, invalid)
        if kind == 'destination' and not role:
            return parent, 'Утка'
        if kind == 'confirm' and not cancel:
            require(all(str(p) in payload.splitlines() for p in files.values())
                    and (not role or '.backup-' in payload), 'Неполное подтверждение комплекта')
            return True
        raise ValueError(f'Неожиданный вопрос {kind} {payload}')

    try:
        if role:
            require(Path(doc.PathName)==files[role], 'Чужой документ')
        result = execute(launch(app, doc), ask, lambda *args: None, catalog=registry())
        print(role or 'create', result.code, result.message[:100], flush=True)
        require(result.code == ('CANCELLED' if cancel else 'UPDATED' if role else 'CREATED'),
                f'{result.code} {result.message}')
        path = Path(app.ActiveDocument.PathName)
        active = next(r for r,p in files.items() if p==path)
        return dict(evidence, code=result.code, active=active)
    finally:
        while app.Documents.Count:
            active = app.ActiveDocument
            require(active and Path(active.PathName) in files.values() and not active.Changed
                    and active.Close(0), 'Не подтверждено закрытие тестового комплекта')


def _cycles(app, path, member, measured, *, cycles=2):
    api = cad.WindowsCom()
    with opened(app, path, discard=True) as doc:
        top = api.query(doc, 'IKompasDocument3D').TopPart
        feat = api.query(top, 'IFeature7')
        unfold = api.query(top, 'ISheetMetalContainer').SheetMetalBendUnfoldParameters
        child = read_envelope(doc)
        roles = storage.resolve_roles(doc, child.record)
        p = application_catalog().get(member.key).unpack(child.record).geometry
        require(member.key in ('cylinder.02', 'cylinder.03'), 'Ожидался круглый патрубок со срезом')
        if member.key=='cylinder.03':
            p = replace(p, shift=measured.shift)
        model = double if member.key=='cylinder.03' else single
        require(child.role==member.role and not unfold.Unfold, 'Неверное начальное состояние')
        model.check_folded(api, top, roles, p)
        results = []
        for _ in range(cycles):
            unfold.Unfold = True
            require(unfold.Unfold, 'Отказ разгибания')
            cad.check_flat(api, feat, 4, p)
            base = max(cad.model_objects(api, feat, 6, 'IFace'), key=lambda f:f.GetArea(0))
            normal = cad.coords(base.GetNormal(.5, .5))
            levels = [sum(a*b for a,b in zip(normal, cad.coords(v.GetPoint())))
                      for v in cad.model_objects(api, feat, 8, 'IVertex') if v.IsTopologyVertex]
            results.append(max(levels)-min(levels))
            unfold.Unfold = False
            require(not unfold.Unfold, 'Отказ сворачивания')
        model.check_folded(api, top, roles, p)
        return results


def measure(app, files, result):
    hashes = _hashes(files)
    with _window(app, files, 'root') as backend:
        snap = capture(backend, Duck())
        require(not snap.conflicts and not snap.changes and not snap.movements, 'Расхождение после открытия')
        layout = Duck().plan_change(dict(snap.root.inputs), snap.measurements)
        errors = []
        separation = assembly._separation
        def record(first, second):
            errors.append(separation(first, second))
            return errors[-1]
        with backend.inspecting(), patch.object(assembly, '_separation', record):
            warnings = backend.verify_joints(layout)
        result.update(actual=dict(snap.actual), revision=snap.root.revision,
                      local=[snap.children[r].record.revision for r in ROLES],
                      ids={link.role:link.occurrence for link in snap.root.links},
                      instances=dict(root=snap.root.instance,
                                     **{r:snap.children[r].record.instance for r in ROLES}),
                      contact={r:snap.measurements[r].L for r in ROLES},
                      foreign=[op[1] for op in snap.foreign['left']], warnings=warnings,
                      errors=errors, hashes=hashes)
    result['cycles'] = {m.role:_cycles(app, files[m.role], m, snap.measurements[m.role])
                        for m in layout.members}
    require(hashes==_hashes(files), 'Проверка развёртки изменила файлы')
    print(result['revision'], result['local'], result['foreign'], errors, flush=True)
    return result


def sample(app, parent, name):
    parent.mkdir()
    files = _files(parent/'Утка')
    invalid = {} if name=='nominal' else None
    row = command(app, parent, None, CASES[name], invalid=invalid)
    data = {name:measure(app, files, row)}
    if name=='nominal':
        data['invalid'] = invalid
        before = _hashes(files)
        cancel = command(app, parent, 'root', dict(H=320), cancel=True)
        data['cancel'] = dict(cancel, before=before, after=_hashes(files))
        _manual(app, files, hole=True)
        for role,(key,value) in EDITS.items():
            row = command(app, parent, role, {key:value})
            data[role] = measure(app, files, row)
    return data
