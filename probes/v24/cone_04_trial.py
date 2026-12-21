"""Run with permission in an empty KOMPAS v24 session. Only touch a new test part."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from razvertka import workflow
from razvertka.catalog import application_catalog
from razvertka.elements.cone_04.adapter import Cone4
from razvertka.kompas_v24.session import Launch, connect
from ruled_lap_v24 import WindowsCom, checked


@contextmanager
def trial_catalog():
    catalog = application_catalog()
    if Cone4.key not in {el.key for el in catalog.list_ready()}:
        catalog.register(Cone4())
    # Storage checks on the hidden folded copy use Record's default catalog.
    # Keep this registration local to the probe process until v24 acceptance.
    with patch("razvertka.record.application_catalog", return_value=catalog):
        yield catalog


def trial(session, folder, catalog):
    element = catalog.get(Cone4.key)
    initial = element.form().inputs
    result = workflow.create(session, element.key, initial, False, catalog=catalog)
    links = result.record.features
    checked(len(links) == 9 and result.measurement.complete, "Начальные размеры и связи")
    print("created", result.record.input, result.notice)
    for flat, data in ((True, dict(initial, B=88.)),
                       (False, dict(initial, H=280., C1=30., C2=18., B=268.)),
                       (True, dict(initial, C1=0., B=90.)),
                       (False, dict(initial, D=330., A=35., B=180., L=7.))):
        result = workflow.edit(session, result, data, flat, catalog=catalog)
        checked(result.measurement.complete and result.measurement.unfolded == flat and
                result.record.features == links and element.matches(result.measurement, element.prepare(data)),
                "Повторное чтение размеров и связей")
        print("edited", result.record.input, result.notice)
    session.assert_current()
    path = folder/"cone-04.m3d"
    checked(not path.exists(), "Новый файл")
    session.document.SaveAs(str(path))
    session.assert_current()
    checked(path.is_file() and Path(session.document.PathName) == path, "Сохранение детали")


def main():
    import win32process

    app = WindowsCom().attach()
    checked(app.GetSystemVersion()[1] == 24 and app.Documents.Count == 0,
            "Требуется КОМПАС v24 без открытых документов")
    hwnd = app.MainWindowHandle
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    request = Launch("create", pid, hwnd, 0, uuid4(), 0)
    folder = Path(__file__).resolve().parents[2]/"build"/"stage1"/"runs"/f"K4-{request.nonce.hex[:8]}"
    folder.mkdir(parents=True)
    print(folder)
    with trial_catalog() as registry, connect(request) as session:
        try:
            trial(session, folder, registry)
        finally:
            doc = session.document
            if doc is not None:
                session.assert_current()
                if not doc.PathName or Path(doc.PathName) == folder/"cone-04.m3d":
                    doc.Close(0)


if __name__ == "__main__":
    main()
