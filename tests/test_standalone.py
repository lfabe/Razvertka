from pathlib import Path
from importlib.util import find_spec
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from razvertka.standalone import parse_launch, data_dir
from tools.package_v24 import check_runtime, make_msi, payload, version_tuple, write_docs


class StandaloneTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32" and sys.version_info[:2] == (3, 12)
                         and find_spec("PyInstaller") and find_spec("win32com"),
                         "Windows package build environment")
    def test_notices_for_worker_libraries(self):
        with TemporaryDirectory() as tmp:
            write_docs(Path(tmp), "0.1.0")
            text = (Path(tmp) / "LICENSES.txt").read_text(encoding="utf-8-sig")
            for name in ("libffi", "Julian R Seward", "Expat maintainers", "OpenSSL",
                         "Jean-loup Gailly", "Mark Hammond", "Bootloader Exception"):
                with self.subTest(name=name):
                    self.assertTrue(name in text, name)

    def test_incomplete_worker_cannot_be_distributed(self):
        dependencies = {"python312.dll", "pythoncom312.dll", "pywintypes312.dll",
                        "tcl86t.dll", "tk86t.dll"}
        modules = {"cone_dialog", "razvertka.ui.window", "razvertka.elements.cylinder_01.model",
                   "razvertka.elements.cylinder_01.form", "razvertka.elements.cylinder_02.form",
                   "razvertka.elements.cylinder_02.model", "razvertka.elements.cylinder_02.reader",
                   "razvertka.elements.cylinder_03.form", "razvertka.elements.cylinder_03.model",
                   "razvertka.elements.cylinder_03.reader", "razvertka.elements.cylinder_04.form",
                   "razvertka.elements.cylinder_04.model", "razvertka.elements.cylinder_04.reader",
                   "razvertka.elements.cylinder_05.form", "razvertka.elements.cylinder_05.model",
                   "razvertka.elements.cylinder_05.reader"}
        modules.update("razvertka.elements.cone_01."+name
                            for name in ("adapter", "form", "model", "solid", "blank", "export"))
        modules.update("razvertka.elements.cone_03."+name
                                for name in ("adapter", "form", "model", "geometry", "reader"))
        modules.update("razvertka.elements.cone_04."+name
                       for name in ("adapter", "form", "geometry", "reader"))
        extra = {
            'elements.transition_02': 'adapter form geometry reader',
            'elements.transition_01': 'adapter form geometry guides model reader',
            'elements.transition_round_rect': 'adapter',
            'elements.elbow_01': 'adapter form geometry reader',
            'elements.elbow_02': 'adapter form',
            'elements.elbow_03': 'adapter form',
            'elements.shaped_rect': 'adapter form geometry reader',
            'elements.shaped_polygon': 'adapter form geometry reader',
            'elements.shaped_flatoval': 'adapter form geometry reader',
            'elements': 'shaped section section_model straight_section section_reader section_form',
            'ui': 'section three_pipes',
            'elements.tee_01': 'adapter form geometry reader',
            'elements.tee_02': 'adapter form geometry leg model reader',
            'elements.tee_03': 'adapter form geometry joint legs model reader',
            'elements.tee_04': 'adapter form geometry joint reader',
            'elements.tee_05': 'adapter form geometry joint',
            'elements.elbow_04': 'adapter form geometry joint',
            'elements.cone_05': 'adapter form geometry reader profile development model trim',
            'elements.cone_06': 'adapter form geometry reader',
            'kompas_v24': 'session assembly kit_backend kit_session kit_storage section',
            'composite': 'commands create edit files inspect joints journal model records recovery repair round_members section_elbow',
        }
        added = {f'razvertka.{package}.{module}' for package, names in extra.items()
                 for module in names.split()}
        modules.update(added)
        check_runtime(dependencies, modules)
        for missing in sorted(added):
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, missing):
                check_runtime(dependencies, modules - {missing})
        for probe in ("probes", "probes.v24.duck_trial"):
            with self.subTest(probe=probe), self.assertRaisesRegex(ValueError, "probes"):
                check_runtime(dependencies, modules | {probe})
        for name in ("adapter", "form", "geometry", "reader"):
            with self.assertRaisesRegex(ValueError, "cone_04"):
                check_runtime(dependencies, modules - {f"razvertka.elements.cone_04.{name}"})
        for missing in dependencies:
            with self.assertRaisesRegex(ValueError, missing):
                check_runtime(dependencies - {missing}, modules)
        with self.assertRaisesRegex(ValueError, "cone_dialog"):
            check_runtime(dependencies, modules - {"cone_dialog"})
        with self.assertRaisesRegex(ValueError, "cylinder_01"):
            check_runtime(dependencies, modules - {"razvertka.elements.cylinder_01.model"})
        for name in ("adapter", "form", "model", "geometry", "reader"):
            with self.assertRaisesRegex(ValueError, "cone_03"):
                check_runtime(dependencies, modules - {f"razvertka.elements.cone_03.{name}"})
        for name in ("form", "model", "reader"):
            for element in ("cylinder_02", "cylinder_03", "cylinder_04", "cylinder_05"):
                with self.assertRaisesRegex(ValueError, element):
                    check_runtime(dependencies, modules - {f"razvertka.elements.{element}.{name}"})

    @unittest.skipUnless(sys.platform == "win32" and sys.version_info[:2] == (3, 12),
                         "Windows MSI build environment")
    def test_msi_remembers_install_folder_for_upgrade_and_removal(self):
        import msilib
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in payload:
                (folder / name).write_bytes(b"stub")
            target = folder / "test.msi"
            make_msi(target, folder, "0.1.0")
            db = msilib.OpenDatabase(str(target), msilib.MSIDBOPEN_READONLY)

            def rows(table):
                view = db.OpenView(f"SELECT * FROM `{table}`")
                view.Execute(None)
                return [tuple(row.GetString(i) for i in range(1, row.GetFieldCount() + 1))
                        for row in iter(view.Fetch, None)]

            try:
                self.assertEqual({row[2].split("|")[-1] for row in rows("File")}, set(payload))
                self.assertIn(("INSTALLDIR", "InstallLocation"), rows("AppSearch"))
                locator, = rows("RegLocator")
                self.assertEqual(locator[0], "InstallLocation")
                self.assertTrue(any(r[1:4] == locator[1:4] and r[4] == "[INSTALLDIR]"
                                    for r in rows("Registry")))
            finally:
                del db

    def test_native_command(self):
        nonce = uuid4()
        for command in ("create", "edit"):
            args = [command, "11", "22", "33", "{%s}" % nonce, "44"]
            launch = parse_launch(args)
            self.assertEqual((launch.mode, launch.pid, launch.main_hwnd, launch.frame_hwnd,
                              launch.nonce, launch.reference), (command, 11, 22, 33, nonce, 44))
            with self.assertRaises(ValueError):
                parse_launch(args + ["--probe", "V06"])
            with self.assertRaises(ValueError):
                parse_launch(["trial"] + args[1:])

    def test_data_separate_from_installation(self):
        self.assertEqual(data_dir(Path("profile")), Path("profile/Razvertka/v24"))

    def test_delivery_allowlist(self):
        self.assertEqual(set(payload), {"Razvertka.rtw", "Razvertka.xml", "RazvertkaWorker.exe",
                                        "README.txt", "LICENSES.txt"})
        self.assertEqual(version_tuple("1.12.400"), (1, 12, 400))
        for invalid in ("1", "256.0.1", "1.256.0", "0.1.65536", "1.0.0.1", "1.0.-1", "01.1.1"):
            with self.assertRaises(ValueError):
                version_tuple(invalid)
