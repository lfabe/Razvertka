from contextlib import nullcontext
import gc
import weakref
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from probes.v24 import worker
from razvertka import commands, workflow
from razvertka.catalog import application_catalog
from razvertka.elements.cone_02.reader import Measurement
from razvertka.kompas_v24 import tree, update
from tests.test_record import sample


class WindowLifetimeTests(unittest.TestCase):
    def test_layout_cancels_delayed_callbacks_before_disposing_tk(self):
        from razvertka.ui.window import Window
        window = Window.__new__(Window)
        window.root = root = Mock()
        window.body, window.controls = Mock(winfo_children=lambda: ()), None
        root.winfo_reqwidth.return_value = root.winfo_reqheight.return_value = 300
        root.winfo_screenwidth.return_value = root.winfo_screenheight.return_value = 900
        root.after.side_effect = ['first', 'second']
        window.layout()
        window.layout()
        root.after_cancel.assert_called_once_with('first')
        window.clear()
        root.after_cancel.assert_called_with('second')
        window.clear()
        self.assertEqual(root.after_cancel.call_count, 2)

    def test_enter_on_cancel_never_submits(self):
        from razvertka.ui.window import Window

        form = NS(done=False, reply=Mock(), values={"D": 300}, cancel_button=object(),
                  cancel=Mock(), busy=Mock(), page=NS(key="cone.02"), flat=Mock(),
                  prompt=NS(edit=True))
        future = form.reply
        self.assertEqual(Window.submit(form, NS(widget=form.cancel_button)), "break")
        form.cancel.assert_called_once()
        future.set_result.assert_not_called()
        form.busy.assert_not_called()

    def test_finished_command_releases_tk_before_next_worker(self):
        from razvertka.ui import window

        roots = []

        class Root:
            def __init__(self):
                roots.append(weakref.ref(self))

            def after(self, delay, callback):
                self.pending = callback

            def mainloop(self):
                self.pending()

            def destroy(self):
                self.pending = None

        class View:
            def __init__(self, root, mode):
                self.root = root
                # Tcl holds callbacks registered by a StringVar even after the
                # corresponding Entry is destroyed.
                self.controls = NS(callback=self.finish)

            def clear(self):
                self.controls = None

            def finish(self, result):
                pass

        class Pool:
            def submit(self, *args):
                return NS(done=lambda: True, result=lambda: commands.CANCELLED)

        # If Tk survives by a reference cycle, a later COM thread could collect it.
        enabled = gc.isenabled()
        gc.disable()
        try:
            with patch.object(window.tk, "Tk", Root), patch.object(window, "Window", View), \
                    patch.object(window, "ThreadPoolExecutor", lambda **kw: nullcontext(Pool())):
                window.run(NS(mode="edit"), None)
            self.assertIsNone(roots[0]())
        finally:
            if enabled:
                gc.enable()


class CommandsTests(unittest.TestCase):
    def setUp(self):
        self.element = application_catalog().get("cone.02")
        self.m = Measurement(200, 80, 80, 2.4, 6, "inner", True, {}, {})
        self.before = NS(element=self.element, record=sample(), measurement=self.m, tree=NS(issues=[]))
        self.session = NS(document=NS(Name="Конус.m3d", PathName="Конус.m3d", DocumentType=4),
                          assert_current=Mock(), _check=Mock())
        self.enterContext(patch("razvertka.composite.commands.read_envelope", return_value=None))
        self.enterContext(patch("razvertka.composite.commands.backend_for"))
        self.ask = Mock(return_value=None)
        self.report = Mock()
        for name in ("inspect", "edit", "create"):
            p = patch.object(workflow, name, return_value=self.before)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        p = patch.object(commands, "connect", return_value=nullcontext(self.session))
        p.start()
        self.addCleanup(p.stop)

    def run_command(self, mode="edit"):
        return commands.execute(NS(mode=mode), self.ask, self.report)

    def test_create_and_cancel(self):
        self.assertEqual(self.run_command("create").code, "CANCELLED")
        prompt = self.ask.call_args.args[1]
        self.assertFalse(prompt.edit)
        self.assertEqual([page.key for page in prompt.pages],
                         ["cone.02", "cylinder.01", "cylinder.02", "cylinder.03", "cylinder.04", "cylinder.05", "cone.01", "cone.03", "cone.04", "cone.05", "cone.06", "transition.02"])
        data = prompt.pages[0].inputs
        self.assertEqual(data, dict(basis="outer", D=300, d=80, H=400, s=2, L=6))
        self.create.assert_not_called()
        self.ask.return_value = ("cone.02", dict(data, s="1,5"), True)
        self.assertEqual(self.run_command("create").code, "CREATED")
        self.create.assert_called_once()
        self.assertTrue(self.create.call_args.args[3])
        self.inspect.assert_not_called()

    def test_sharp_export_on_unchanged_edit_and_failure(self):
        from razvertka.elements.cone_01.solid import Measurement as SharpMeasurement
        element = application_catalog().get("cone.01")
        data = element.form().inputs
        self.before.element = element
        self.before.record = NS(element=element.key)
        self.before.measurement = SharpMeasurement(data, {}, {})
        self.ask.return_value = (element.key, data, False, ("build", ("dxf",)))
        with patch.object(type(element), "export", return_value="build/result") as export:
            result = self.run_command()
            self.assertEqual(result.code, "UNCHANGED")
            self.assertIn("build/result", result.message)
            export.assert_called_once_with(self.session, element.prepare(data).geometry, "build", ("dxf",))
            export.side_effect = OSError("disk")
            result = self.run_command()
            self.assertEqual(result.code, "EXPORT_FAILED")
            self.assertTrue(result.warning)
            self.assertIn("disk", result.message)

    def test_build_notice_and_foreign_error_are_both_reported(self):
        self.before.notice = "Отклонение среза 0,022 мм"
        self.before.tree.issues = [NS(name="Отверстие", error=32)]
        result = commands._success(self.before, None)
        self.assertIn(self.before.notice, result.message)
        self.assertIn("Отверстие", result.message)
        self.assertTrue(result.warning)

    def test_actual_inner_state_and_cancel(self):
        self.run_command()
        prompt = self.ask.call_args.args[1]
        page, = prompt.pages
        self.assertTrue(prompt.edit and prompt.flat and page.complete)
        self.assertEqual(page.inputs, dict(basis="inner", D=200, d=80, H=80, s=2.4, L=6))
        self.assertIn("Конус.m3d", prompt.document)
        self.edit.assert_not_called()

    def test_partial_has_no_saved_width(self):
        self.before.measurement = replace(self.m, D=320, d=100, L=None, basis="outer",
                                          changes={"D": (300, 320)}, errors={"L": "Нет контакта"})
        self.ask.return_value = ("cone.02", {}, True)
        self.assertEqual(self.run_command().code, "INCOMPLETE")
        page = self.ask.call_args.args[1].pages[0]
        self.assertIsNone(page.inputs["L"])
        self.assertEqual(page.inputs["D"], 320)
        self.assertFalse(page.complete)
        for text in ("300", "320", "Нет контакта"):
            self.assertIn(text, page.notice)
        self.edit.assert_not_called()

    def test_partial_profile_does_not_need_a_seam_width(self):
        page = self.element.form(replace(self.m, L=None, errors={"L": "Нет контакта"}))
        profile = page.profile()
        self.assertEqual((profile.bottom, profile.top, profile.height), (206, 86, 80))
        self.assertIsNone(page.inputs["L"])
        self.assertIsNone(self.element.form(replace(self.m, D=None)).profile())

    def test_measurement_format(self):
        from razvertka.elements.cone_02.form import number
        self.assertEqual(number(11.9999999932), "12")
        self.assertEqual(number(12345.123456), "12345,123456")
        self.assertEqual(number(0.00000001), "1e-08")

    def test_switching_edit_basis_preserves_cone(self):
        from razvertka.elements.cone_02.form import ConeControls
        fields = {k: Mock() for k in ("D", "d")}
        inner = Mock()
        params = self.element.prepare(self.element.form(self.m).inputs).geometry
        controls = NS(inner=inner, fields=fields, params=params, editing=True, changed=Mock())
        for basis, diameters in [(False, ("206", "86")), (True, ("200", "80"))]:
            inner.get.return_value = basis
            ConeControls.switch_basis(controls)
            for key, value in zip(("D", "d"), diameters):
                fields[key].set.assert_called_with(value)
        controls.editing = False
        ConeControls.switch_basis(controls)
        self.assertEqual(fields["D"].set.call_count, 2)

    def test_reject_different_element_or_invalid_values(self):
        self.ask.return_value = ("other", {}, True)
        self.assertEqual(self.run_command().code, "INVALID_INPUT")
        self.ask.return_value = ("cone.02", dict(basis="outer", D=80, d=80, H=400, s=2, L=6), False)
        self.assertEqual(self.run_command().code, "INVALID_INPUT")
        self.edit.assert_not_called()

    def test_edit_reports_foreign_error(self):
        values = self.element.form().inputs
        self.ask.return_value = ("cone.02", values, False)
        self.edit.return_value = NS(record=replace(sample(), revision=2),
                                    tree=NS(issues=[NS(name="Отверстие", error=32)]))
        result = self.run_command()
        self.edit.assert_called_once_with(self.session, self.before, values, False)
        self.assertEqual(result.code, "UPDATED")
        self.assertIn("Отверстие", result.message)
        self.assertIn("32", result.message)
        self.assertTrue(result.warning)

    def test_stale_requires_fresh_confirmation(self):
        self.edit.side_effect = update.UpdateError("STALE_SNAPSHOT", "Изменилась высота")
        self.ask.side_effect = [("cone.02", self.element.form().inputs, False), True, None]
        self.assertEqual(self.run_command().code, "CANCELLED")
        self.assertEqual(self.inspect.call_count, 2)
        self.assertEqual(self.edit.call_count, 1)
        self.assertEqual([c.args[0] for c in self.ask.call_args_list], ["form", "reload", "form"])

    def test_missing_link_confirm_or_cancel(self):
        self.inspect.side_effect = tree.MissingRole("cut")
        with patch.object(commands.storage, "read_record", return_value=sample()), \
                patch.object(tree, "repair_link", return_value=sample()) as repair:
            self.ask.return_value = False
            self.assertEqual(self.run_command().code, "CANCELLED")
            repair.assert_not_called()
            self.ask.return_value = True
            self.assertEqual(self.run_command().code, "LINK_REPAIRED")
            repair.assert_called_once()
            self.assertEqual(repair.call_args.args[2], "cut")
            self.edit.assert_not_called()

    def test_save_as_while_form_open(self):
        def answer(*_):
            self.session.document.PathName = "Другая.m3d"
            return "cone.02", self.element.form().inputs, False
        self.ask.side_effect = answer
        self.assertEqual(self.run_command().code, "DOCUMENT_CHANGED")
        self.edit.assert_not_called()

    def test_interactive_build_allows_explicit_diagnostics(self):
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp) / "runs"):
            ini = Path(tmp) / "bin" / "Razvertka.ini"
            ini.parent.mkdir()
            ini.write_text("[worker]\nMode=interactive\n", encoding="utf-16")
            args = ["edit", "100", "20", "10", sample().instance, "5"]
            self.assertEqual(worker.request_from_args(args)[1], "interactive")
            self.assertEqual(worker.request_from_args(args + ["--probe", "V02"])[1], "V02")
