"""Kit command routing on the command STA. Only values go to Tk."""
from dataclasses import replace
from pathlib import Path

from razvertka.commands import Prompt, Result
from razvertka.kompas_v24.kit_backend import KitBackend
from razvertka.kompas_v24.kit_session import KitSession
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.session import ASSEMBLY, SessionError
from razvertka.kompas_v24.tree import MissingRole
from .create import create
from .edit import edit
from .files import file_set, require
from .inspect import capture, validate_change
from .journal import pending
from .model import KitError, Outcome
from .records import Child, Root
from .recovery import resume
from .repair import inspect_break, repair


_CANCEL = Outcome('CANCELLED', None, (), None)


def backend_for(session):
    return KitBackend(KitSession(session, read_envelope=read_envelope))


def kit_result(outcome):
    title = {
        'CREATED': 'Комплект создан и сохранён.',
        'UPDATED': 'Комплект перестроен и сохранён.',
        'UNCHANGED': 'Размеры и положения звеньев не изменились.',
        'LINK_REPAIRED': 'Связь восстановлена. Для изменения размеров снова вызовите «Изменить».',
        'RECOVERED': 'Восстановлено исходное состояние комплекта. Повторите команду для изменения.',
        'RECOVERY_REQUIRED': 'Проверьте комплект перед продолжением.',
        'INCOMPLETE': 'Создание комплекта не завершено.',
        'CANCELLED': '',
    }.get(outcome.code, outcome.code)
    lines = [title, *outcome.warnings]
    if outcome.backup:
        lines.append(f'Резервная копия — {outcome.backup}')
    warning = bool(outcome.warnings) or outcome.code in ('RECOVERED', 'RECOVERY_REQUIRED', 'INCOMPLETE')
    return Result(outcome.code, '\n'.join(dict.fromkeys(filter(None, lines))), warning, outcome.paths)


def run_kit(backend, element, before, inputs: dict, ask) -> Outcome:
    require(type(inputs) is dict and all(type(k) is str and type(v) in (float, int, str)
            for k, v in inputs.items()), 'Неверные параметры комплекта.', 'INVALID_INPUT')
    inputs = inputs.copy()
    if before is None:
        layout = element.prepare(inputs)
        destination = ask('destination', element.title)
        if destination is None:
            return _CANCEL
        require(isinstance(destination, tuple) and len(destination) == 2 and isinstance(destination[0], Path),
                'Выберите папку и имя комплекта.', 'INVALID_INPUT')
        parent, name = destination
        files = file_set(parent, name, element.suffixes(layout.inputs))
        text = 'Создать новую папку и сохранить комплект?'
    else:
        layout = validate_change(before, inputs)
        files = before.files
        text = ('Перестроить и сохранить комплект? Перечисленные документы будут закрыты '
                f'и открыты заново.\nРезервная копия — {before.backup}')
        moved = before.moved(layout)
        if moved:
            text += '\nПереместятся — ' + ', '.join(files[r].name for r in moved)
    if ask('confirm', text + '\n\n' + '\n'.join(str(p) for p in files.values())) is not True:
        return _CANCEL
    if before is None:
        root = create(backend, element, inputs, parent, name)
        return Outcome('CREATED', root.revision, backend.warnings, None, tuple(files.values()))
    outcome = edit(backend, before, inputs)
    if outcome.code in ('UPDATED', 'UNCHANGED', 'RECOVERED'):
        return replace(outcome, paths=tuple(files.values()))
    return outcome


def _repair(backend, ask):
    missing = inspect_break(backend)
    if missing.kind == 'file':
        candidate = ask('original', (missing.reason, missing.path.parent))
    else:
        candidate = backend.choose(missing, lambda text: ask('select', text))
    return repair(backend, missing, candidate, lambda text: ask('repair', text))


def _edit(backend, element, ask):
    try:
        before = capture(backend, element)
    except (KitError, MissingRole) as exc:
        if exc.code not in ('MISSING', 'UNVERIFIED_LINK', 'UNVERIFIED_ASSEMBLY', 'MISSING_ROLE'):
            raise
        try:
            return _repair(backend, ask)
        except KitError as failure:
            raise KitError(failure.code, f'{exc} {failure}', failure.role) from failure
    if before.origin != 'root':
        # Block inconsistent neighbours before displaying a seam-only form.
        allowed = element.editable_fields(before.origin, before.root.inputs)
        validate_change(before, {k: before.actual.get(k) for k in allowed})
    page = element.form(before)
    answer = ask('form', Prompt((page,), True, before.files[before.origin].name))
    if answer is None:
        return _CANCEL
    require(isinstance(answer, tuple) and len(answer) == 3 and answer[0] == element.key
            and answer[2] is False, 'Нельзя заменить тип или развернуть сборку.', 'INVALID_INPUT')
    return run_kit(backend, element, before, answer[1], ask)


def route_edit(session, registry, ask):
    """None is reserved for an ordinary standalone part."""
    doc = session.document
    original = doc.PathName
    owner = None
    while True:
        session._check(routing=True)
        require(doc.PathName == original, 'Изменился путь исходного документа.', 'DOCUMENT_CHANGED')
        backend = backend_for(session)
        path = Path(original)
        if original and path.is_absolute() and path.parent.is_dir():
            # A neighbouring kit's journal must never capture a standalone document.
            journal = pending(path.parent)
            if journal is None or path in journal.files.values():
                outcome = resume(backend, path.parent, lambda text: ask('recovery', text))
                if outcome is not None:
                    if journal and outcome.code in ('CREATED', 'UPDATED', 'RECOVERED', 'LINK_REPAIRED'):
                        outcome = replace(outcome, paths=tuple(journal.files.values()))
                    return kit_result(outcome)
        record = read_envelope(doc)
        if record is None:
            require(owner is None and doc.DocumentType != ASSEMBLY, 'Нет подтверждённой записи комплекта.',
                    'UNVERIFIED_LINK')
            return None
        require(original and isinstance(record, (Child, Root)), 'Сначала сохраните комплект.',
                'UNVERIFIED_LINK')
        identity = ((record.parent, record.role, record.record.instance) if isinstance(record, Child)
                    else (record.instance, 'root'))
        require(owner is None or owner == identity, 'Изменилась принадлежность документа.',
                'UNVERIFIED_LINK')
        owner = identity
        try:
            if isinstance(record, Child):
                with backend.inspecting() as (_, entry):
                    record = backend.envelope('root', entry.parent/record.root_file)
            require(isinstance(record, Root) and any(e.key == record.key for e in registry.list_ready())
                    and registry.kind(record.key) == 'composite',
                    'Тип сборки не зарегистрирован в этом каталоге.', 'UNVERIFIED_LINK')
            return kit_result(_edit(backend, registry.get(record.key), ask))
        except (KitError, SessionError) as exc:
            if exc.code != 'STALE_SNAPSHOT':
                raise
            if ask('reload', 'Комплект изменился во время ввода. Перечитать размеры из модели?') is not True:
                return kit_result(_CANCEL)
