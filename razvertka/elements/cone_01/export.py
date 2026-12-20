"""Independent outlines. Never switch the part to native Unfold."""
import math
from pathlib import Path
from uuid import uuid4

from ruled_lap_v24 import WindowsCom, checked
from .blank import Arc, outline


FORMATS = ("cdw", "frw", "dxf")


def write_dxf(path, edges):
    with path.open("x", encoding="ascii", newline="\r\n") as stream:
        def emit(*groups):
            for value in groups:
                print(format(value, ".15g") if isinstance(value, float) else value, file=stream)

        emit(0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1015",
             9, "$INSUNITS", 70, 4, 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES")
        for i, e in enumerate(edges, 256):
            arc = isinstance(e, Arc)
            emit(0, "ARC" if arc else "LINE", 5, format(i, "X"), 100, "AcDbEntity", 8, 0)
            if arc:
                a, b = sorted((e.angle, e.angle+e.sweep))
                emit(100, "AcDbCircle", 10, e.center.real, 20, e.center.imag, 30, 0,
                     40, e.radius, 100, "AcDbArc", 50, math.degrees(a) % 360, 51, math.degrees(b) % 360)
            else:
                emit(100, "AcDbLine", 10, e.start.real, 20, e.start.imag, 30, 0,
                     11, e.end.real, 21, e.end.imag, 31, 0)
        emit(0, "ENDSEC", 0, "EOF")


def _draw(com, view, edges):
    geo = com.query(view, "IDrawingContainer")
    for e in edges:
        if isinstance(e, Arc):
            item = com.query(geo.Arcs.Add(), "IArc")
            item.Xc, item.Yc, item.Radius = e.center.real, e.center.imag, e.radius
            item.Angle1 = math.degrees(e.angle) % 360
            item.Angle2 = math.degrees(e.angle+e.sweep) % 360
            item.Direction = e.sweep < 0
        else:
            item = com.query(geo.LineSegments.Add(), "ILineSegment")
            item.X1, item.Y1 = e.start.real, e.start.imag
            item.X2, item.Y2 = e.end.real, e.end.imag
        item.Style = 1
        checked(item.Update() and abs(complex(item.X1, item.Y1)-e.start) < .001
                and abs(complex(item.X2, item.Y2)-e.end) < .001, "Запись контура развёртки")


def _native(session, path, edges):
    com = WindowsCom()
    drawing = path.suffix == ".cdw"
    doc = session.document.Application.Documents.Add(1 if drawing else 2, False)
    checked(doc is not None, "Создание 2D-документа")
    try:
        views = com.query(doc, "IKompasDocument2D").ViewsAndLayersManager.Views
        if drawing:
            view = com.query(views.Add(1), "IView")
            # Fit inside an A4 frame above the title block. Geometry stays 1:1 in the view.
            radius = max(abs(e.center)+e.radius if isinstance(e, Arc) else abs(e.start) for e in edges)
            denominator = next((k for k in (1, 2, 2.5, 4, 5, 10, 15, 20, 25, 40, 50, 75, 100,
                                             200, 400, 500, 800, 1000) if radius/k <= 85), None)
            if denominator is None:
                raise ValueError("Контур слишком велик для листа A4.")
            view.X, view.Y, view.Scale, view.Name = 112., 175., 1/denominator, "Развёртка"
            checked(view.Update(), "Размещение вида")
        else:
            view = com.query(views.Item(0), "IView")
        _draw(com, view, edges)
        if path.exists():
            raise FileExistsError(path)
        doc.SaveAs(str(path))
        checked(path.is_file() and path.stat().st_size, "Сохранение развёртки")
    finally:
        doc.Close(0)
    session.assert_current()


def export(session, cone, directory, formats):
    if not formats or not set(formats) <= set(FORMATS):
        raise ValueError("Выберите формат развёртки.")
    edges = outline(cone)
    session.assert_current()
    folder = Path(directory).resolve()/("Cone211-"+uuid4().hex[:8])
    folder.mkdir()
    for fmt in formats:
        session.assert_current()
        path = folder/("Cone211."+fmt)
        if fmt == "dxf":
            write_dxf(path, edges)
        else:
            _native(session, path, edges)
    return folder
