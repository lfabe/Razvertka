"""Shared commands. Only element adapters see the geometry API."""
from contextlib import ExitStack
from dataclasses import replace

from razvertka.catalog import prepare_inputs, application_catalog
from razvertka.kompas_v24 import storage, update
from razvertka.record import Record


def _build_new(context, element, params, instance):
    roles = element.build(context, params, {})
    context.session.assert_current()
    doc = context.created
    if doc is None or doc is not context.session.document or doc.PathName:
        raise RuntimeError("Не подтверждена новая деталь.")
    element.verify(context, roles, params)
    record = Record(instance=instance, element=element.key, algorithm=element.algorithm,
                    input=params.input, seam=params.seam, sheet=params.sheet,
                    features=storage.feature_ids(doc, roles))
    context.session.assert_current()
    return record


def _check_created(context, result, record, element, params):
    actual = result.measurement
    if (result.document is not context.created or result.record != record or not actual.complete
            or actual.changes or actual.unfolded != context.flat or not element.matches(actual, params)):
        raise RuntimeError("Контрольное чтение не подтвердило построение.")


def create(session, key, inputs, flat, *, catalog=None):
    catalog = catalog or application_catalog()
    element = catalog.for_command(key)
    if inputs is None:
        return None
    params = prepare_inputs(element, inputs, flat)
    session.assert_current()
    with ExitStack() as stack:
        context = update.BuildContext(session, flat, stack=stack)
        try:
            record = _build_new(context, element, params, str(session.request.nonce))
            doc = context.created
            if storage.read_record(doc, catalog=catalog) is not None:
                raise RuntimeError("В детали уже есть запись элемента.")
            session.assert_current()
            storage.write_record(doc, record, catalog=catalog)
            result = inspect(session, catalog=catalog)
            _check_created(context, result, record, element, params)
            return replace(result, notice=context.notice) if context.notice else result
        except Exception as exc:
            # The caller may have switched tabs. Never close or save an uncertain document.
            if context.created is None:
                raise
            raise update.UpdateError("CREATE_FAILED",
                                     f"Создание не подтверждено. Проверьте открытую заготовку. {exc}") from exc


def inspect(session, *, catalog=None):
    return update.capture(session, catalog=catalog)


def edit(session, before, inputs, flat, *, catalog=None):
    if inputs is None:
        return None
    return update.apply_edit(session, before, update.Change(inputs, flat), catalog=catalog)
