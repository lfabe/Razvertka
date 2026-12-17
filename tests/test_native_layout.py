"""Check the v24 library's command contract without loading KOMPAS."""
from pathlib import Path
import re
import unittest
from uuid import UUID
import xml.etree.ElementTree as ET


NATIVE = Path(__file__).resolve().parents[1] / "native" / "Razvertka"


class NativeLayoutTests(unittest.TestCase):
    def test_command_resources_match(self):
        app = ET.parse(NATIVE / "Razvertka.xml").getroot()
        self.assertEqual(app.tag, "application")
        self.assertEqual(app.get("showInMenu"), "true")
        toolbar_set = app.find("toolBarSet")
        toolbar = toolbar_set.find("toolBar[@title]")
        guids = [UUID(node.attrib["id"]) for node in (app, toolbar_set, toolbar)]
        self.assertEqual(len(set(guids)), len(guids))
        tray = app.find("toolBarTray[@id='m3d_main']/toolBarSet")
        self.assertEqual(tray.get("id"), toolbar_set.get("id"))

        items = toolbar.findall(".//appCommand")
        self.assertEqual(len(items), 2)
        commands = {int(item.attrib["id"]): item.attrib["title"] for item in items}
        self.assertEqual(commands, {1: "Создать", 2: "Изменить"})
        menu = app.find("menu")
        self.assertEqual(menu.get("id"), app.get("id"))
        self.assertEqual([int(i.attrib["id"]) for i in menu.findall("appItem")], [1, 2])

        header = (NATIVE / "resource.h").read_text(encoding="utf-8")
        ids = dict(re.findall(r"#define\s+(\w+)\s+(\d+)", header))
        rc = (NATIVE / "Razvertka.rc").read_text(encoding="utf-8")
        self.assertIn("IDR_LIB MENU", rc)
        self.assertIn(f'IDR_LIB "{app.attrib["title"]}"', rc)
        entries = re.findall(r'MENUITEM\s+"([^"]+)",\s*(\w+)', rc)
        self.assertEqual([(int(ids[key]), label) for label, key in entries],
                         list(commands.items()))

        exports = (NATIVE / "Razvertka.def").read_text(encoding="utf-8")
        self.assertEqual(exports.split(), [
            "EXPORTS", "LIBRARYENTRY", "@1", "LIBRARYID", "@2",
        ])
