"""Trial of ID 213 on a new part only. Requires permission and an empty v24 session.

Run with python -m probes.v24.cone_03_trial. No production catalog changes.
"""
from pathlib import Path
from uuid import uuid4

from razvertka import workflow
from razvertka.catalog import application_catalog
from razvertka.kompas_v24.session import Launch, connect
from ruled_lap_v24 import WindowsCom, checked


def trial(session, folder):
    element = application_catalog().get("cone.03")
    initial = element.form().inputs
    result = workflow.create(session, element.key, initial, False)
    print("created", result.measurement, result.notice)
    for flat, data in ((True, dict(initial, H1=145., H2=245., B=90.)),
                       (False, dict(initial, D=330., A=35., B=180., L=7.))):
        result = workflow.edit(session, result, data, flat)
        checked(result.measurement.complete and result.measurement.unfolded == flat and
                result.element.matches(result.measurement, element.prepare(data)),
                "Повторное чтение после изменения")
        print("edited", result.measurement, result.notice)
    session.assert_current()
    path = folder/"cone-03.m3d"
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
    folder = Path(__file__).resolve().parents[2]/"build"/"stage1"/"runs"/f"K3-{request.nonce.hex[:8]}"
    folder.mkdir(parents=True)
    print(folder)
    with connect(request) as session:
        try:
            trial(session, folder)
        finally:
            doc = session.document
            if doc is not None:
                session.assert_current()
                if not doc.PathName or Path(doc.PathName) == folder/"cone-03.m3d":
                    doc.Close(0)


if __name__ == "__main__":
    main()
