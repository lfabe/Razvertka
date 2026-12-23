"""Run with permission in an empty KOMPAS v24 session. Only touch a new test part."""
from pathlib import Path
from uuid import uuid4

from razvertka import workflow
from razvertka.catalog import application_catalog
from razvertka.elements.cone_06.adapter import Cone6
from razvertka.kompas_v24.session import Launch, connect
from ruled_lap_v24 import WindowsCom, checked


def trial(session, folder):
    catalog = application_catalog()
    element = catalog.get(Cone6.key)
    initial = element.form().inputs
    result = workflow.create(session, element.key, initial, False, catalog=catalog)
    links = result.record.features
    checked(len(links) == 11 and result.measurement.complete, "Начальные размеры и связи")
    print("created", result.record.input, result.notice)
    for flat, data in ((True, dict(initial, E=12., F=42., B=67.)),
                       (False, dict(initial, H=320., B=90., L=7., basis="inner")),
                       (False, dict(initial, E=15., F=0., B=270.)),
                       (False, dict(initial, E=15., F=15., B=0.)),
                       (True, dict(initial, E=0., F=30., B=359.5))):
        result = workflow.edit(session, result, data, flat, catalog=catalog)
        checked(result.measurement.complete and result.measurement.unfolded == flat and
                result.record.features == links and element.matches(result.measurement, element.prepare(data)),
                "Повторное чтение размеров и связей")
        print("edited", result.record.input, result.notice)
    session.assert_current()
    path = folder/"cone-06.m3d"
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
    folder = Path(__file__).resolve().parents[2]/"build"/"stage1"/"runs"/f"K6-{request.nonce.hex[:8]}"
    folder.mkdir(parents=True)
    print(folder)
    with connect(request) as session:
        try:
            trial(session, folder)
        finally:
            doc = session.document
            if doc is not None:
                session.assert_current()
                if not doc.PathName or Path(doc.PathName) == folder/"cone-06.m3d":
                    doc.Close(0)


if __name__ == "__main__":
    main()
