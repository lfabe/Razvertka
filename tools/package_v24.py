"""Build a per-user x64 MSI and a portable ZIP from the same five files."""
import hashlib
from pathlib import Path
import sys
from uuid import UUID, uuid5
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/package/native"
FAMILY = UUID("afaa4ec6-af3f-44e1-bbd8-31413dd3ebc0")
payload = ("Razvertka.rtw", "Razvertka.xml", "RazvertkaWorker.exe",
           "README.txt", "LICENSES.txt")


def version_tuple(version):
    parts = version.split(".")
    if len(parts) != 3 or any(not p.isascii() or not p.isdecimal() or
                              str(int(p)) != p or int(p) > limit
                              for p, limit in zip(parts, (255, 255, 65535))):
        raise ValueError("Expected an MSI version such as 0.1.0")
    return tuple(map(int, parts))


def guid(value):
    return "{" + str(value).upper() + "}"


def check_runtime(dlls, modules):
    required = {"python312.dll", "pythoncom312.dll", "pywintypes312.dll",
                "tcl86t.dll", "tk86t.dll"}
    required_modules = {"cone_dialog", "razvertka.ui.window", "razvertka.elements.cylinder_01.model",
                        "razvertka.elements.cylinder_01.form", "razvertka.elements.cylinder_02.form",
                        "razvertka.elements.cylinder_02.model", "razvertka.elements.cylinder_02.reader",
                        "razvertka.elements.cylinder_03.form", "razvertka.elements.cylinder_03.model",
                        "razvertka.elements.cylinder_03.reader", "razvertka.elements.cylinder_04.form",
                        "razvertka.elements.cylinder_04.model", "razvertka.elements.cylinder_04.reader",
                        "razvertka.elements.cylinder_05.form", "razvertka.elements.cylinder_05.model",
                        "razvertka.elements.cylinder_05.reader"}
    required_modules.update("razvertka.elements.cone_01."+name
                            for name in ("adapter", "form", "model", "solid", "blank", "export"))
    required_modules.update("razvertka.elements.cone_03."+name
                            for name in ("adapter", "form", "model", "geometry", "reader"))
    required_modules.update("razvertka.elements.cone_04."+name
                            for name in ("adapter", "form", "geometry", "reader"))
    for package, names in (
        ("elements.cone_05", "adapter development form geometry model profile reader trim"),
        ("elements.cone_06", "adapter form geometry reader"),
        ("elements.transition_02", "adapter form geometry reader"),
        ("elements.transition_01", "adapter form geometry guides model reader"),
        ("elements.transition_round_rect", "adapter"),
        ("elements.elbow_01", "adapter form geometry reader"),
        ("elements.elbow_02", "adapter form"),
        ("elements.elbow_03", "adapter form"),
        ("elements.shaped_rect", "adapter form geometry reader"),
        ("elements.shaped_polygon", "adapter form geometry reader"),
        ("elements.shaped_flatoval", "adapter form geometry reader"),
        ("elements", "shaped section section_model straight_section section_reader section_form"),
        ("ui", "section three_pipes"),
        ("elements.tee_01", "adapter form geometry reader"),
        ("elements.tee_02", "adapter form geometry leg model reader"),
        ("elements.tee_03", "adapter form geometry joint legs model reader"),
        ("elements.tee_04", "adapter form geometry joint reader"),
        ("elements.tee_05", "adapter form geometry joint"),
        ("elements.elbow_04", "adapter form geometry joint"),
        ("kompas_v24", "session assembly kit_backend kit_session kit_storage section"),
        ("composite", "commands create edit files inspect joints journal model records recovery repair round_members section_elbow"),
    ):
        required_modules.update(f"razvertka.{package}.{name}" for name in names.split())
    if any(name.split(".", 1)[0] == "probes" for name in modules):
        raise ValueError("Diagnostic probes in production worker")
    missing = (required - dlls) | (required_modules - modules)
    if missing:
        raise ValueError("Incomplete worker: " + ", ".join(sorted(missing)))


def audit_worker(path):
    import pefile
    from PyInstaller.archive.readers import CArchiveReader

    with pefile.PE(str(path), fast_load=True) as pe:
        if pe.FILE_HEADER.Machine != 0x8664:
            raise ValueError("Expected x64 worker")
    archive = CArchiveReader(str(path))
    dlls = {Path(name).name.lower() for name in archive.toc}
    modules = set(archive.open_embedded_archive("PYZ.pyz").toc)
    check_runtime(dlls, modules)
    if (Path(sys.base_prefix) / "conda-meta").exists():
        # These dependencies are easy to miss when building outside an
        # activated Conda environment. Check imports, not the build PATH.
        for name in archive.toc:
            if name.lower().endswith(".pyd"):
                with pefile.PE(data=archive.extract(name), fast_load=True) as pe:
                    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
                    for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", ()):
                        dll = entry.dll.decode("ascii").lower()
                        if dll.startswith(("lib", "ffi-")) and dll not in dlls:
                            raise ValueError(f"{name} requires {dll}")


def make_msi(target, folder, version):
    # msilib is a Windows-only build dependency of Python 3.12.
    import msilib as m
    from msilib import schema, sequence, text

    version_tuple(version)
    upgrade = guid(FAMILY)
    product = guid(uuid5(FAMILY, version))
    db = m.init_database(str(target), schema, "Razvertka - KOMPAS-3D v24 (x64)",
                         product, version, "Razvertka")
    summary = db.GetSummaryInformation(2)
    summary.SetProperty(m.PID_WORDCOUNT, 10)  # embedded cabinet, no elevation
    summary.SetProperty(m.PID_PAGECOUNT, 500)
    summary.Persist()
    m.add_data(db, "Property", [
        ("UpgradeCode", upgrade), ("ARPNOMODIFY", "1"), ("LIMITUI", "1"),
        ("SecureCustomProperties", "OLDER;NEWER;INSTALLDIR"),
        ("MSIRESTARTMANAGERCONTROL", "Disable"),
    ])
    m.add_data(db, "Upgrade", [
        (upgrade, None, version, None, 0, None, "OLDER"),
        (upgrade, version, None, None, 2 | 256, None, "NEWER"),  # detect only, inclusive
    ])
    m.add_data(db, "LaunchCondition", [
        ("Installed OR (VersionNT64 AND NOT ALLUSERS)", "Install for the current user on Windows x64."),
        ("Installed OR NOT NEWER", "A newer version of Razvertka is already installed."),
    ])
    m.add_tables(db, text)
    for table in ("InstallUISequence", "InstallExecuteSequence"):
        # Detect downgrades before LaunchConditions. Remove the older product
        # inside the rollback transaction, before writing new unversioned files.
        order = {"FindRelatedProducts": 50, "RemoveExistingProducts": 1501}
        m.add_data(db, table, [(action, condition, order.get(action, number))
                               for action, condition, number in getattr(sequence, table)
                               if number > 0])

    m.add_data(db, "Directory", [
        ("TARGETDIR", None, "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."),
        ("ProgramsDir", "LocalAppDataFolder", "Programs"),
        ("PluginDir", "ProgramsDir", "RAZVER~1|Razvertka"),
        ("INSTALLDIR", "PluginDir", "v24"),
    ])
    m.add_data(db, "Feature", [("Plugin", None, "Razvertka", None, 1, 1, "INSTALLDIR", 0)])
    # Uninstall and the nested removal during a major upgrade don't inherit
    # the original command line. Resolve its destination before costing.
    location = (1, r"Software\Razvertka\v24", "InstallLocation")
    m.add_data(db, "Registry", [("InstallLocation", *location, "[INSTALLDIR]", "Razvertka_rtw")])
    m.add_data(db, "RegLocator", [("InstallLocation", *location, 16 | 2)])
    m.add_data(db, "AppSearch", [("INSTALLDIR", "InstallLocation")])
    cab = m.CAB("plugin.cab")
    for name in payload:
        path = folder / name
        key = name.replace(".", "_")
        index, file_id = cab.append(str(path), name, key)
        # Use a per-user registry key path for each x64 component.
        m.add_data(db, "Component", [(key, guid(uuid5(FAMILY, name)), "INSTALLDIR",
                                      256 | 4, None, key)])
        m.add_data(db, "Registry", [(key, 1, r"Software\Razvertka\v24", name,
                                     "[#" + file_id + "]", key)])
        m.add_data(db, "FeatureComponents", [("Plugin", key)])
        filename = f"RZV{index}{path.suffix}|{name}"
        m.add_data(db, "File", [(file_id, key, filename, path.stat().st_size,
                                 None, None, 512, index)])
    cab.commit(db)


def write_docs(folder, version):
    from importlib.metadata import distribution

    guide = (ROOT / "docs/install-v24.md").read_text(encoding="utf-8")
    (folder / "README.txt").write_text(f"Razvertka {version}\n\n{guide}", encoding="utf-8-sig")
    base = Path(sys.base_prefix)
    tk = "Library/lib/tk8.6/license.terms" if (base / "Library").exists() else "tcl/tk8.6/license.terms"
    win32 = distribution("pywin32")
    freezer = distribution("pyinstaller")
    copying = next(item for item in freezer.files if item.name == "COPYING.txt")
    terms = {"Python": base / "LICENSE_PYTHON.txt", "Tcl/Tk": base / tk,
             "pywin32": win32.locate_file("win32/license.txt"),
             "win32com": win32.locate_file("win32com/License.txt"),
             "PyInstaller": freezer.locate_file(copying),
             "Runtime": ROOT / "tools/runtime-notices.txt"}
    with (folder / "LICENSES.txt").open("w", encoding="utf-8-sig") as stream:
        for component, notice in terms.items():
            stream.write(component + "\n\n" + notice.read_text(encoding="utf-8") + "\n\n")


def package(version):
    version_tuple(version)
    audit_worker(WORK / "RazvertkaWorker.exe")
    write_docs(WORK, version)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    stem = f"Razvertka-v24-{version}-x64"
    msi, archive = (dist / (stem + ext) for ext in (".msi", ".zip"))
    make_msi(msi, WORK, version)
    with ZipFile(archive, "w", ZIP_DEFLATED) as z:
        for name in payload:
            z.write(WORK / name, name)
    with (dist / (stem + ".sha256")).open("w", encoding="ascii") as sums:
        for path in (msi, archive):
            print(path)
            sums.write(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")


if __name__ == "__main__":
    package(sys.argv[1])
