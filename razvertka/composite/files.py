"""Local kit paths and a nonblocking, process-owned directory lock."""
from contextlib import contextmanager
import os
from pathlib import Path, PureWindowsPath
import stat

from .model import KitError


def require(ok, message, code='INVALID_PATH'):
    if not ok:
        raise KitError(code, message)


def component(name):
    """One Windows path component, never a drive, device, stream or alias."""
    require(type(name) is str and name and name == name.strip() and not name.endswith('.')
            and not any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
            and not PureWindowsPath(name).is_reserved(),
            f"Недопустимое имя файла или папки: {name!r}")
    return name


def inspect_path(path: Path, *, directory=False, missing=False):
    """Reject redirection, including dangling links, on every access."""
    require(isinstance(path, Path) and path.is_absolute() and '..' not in path.parts
            and not path.anchor.startswith('\\\\'), f"Нужен абсолютный локальный путь: {path}")
    if path.name:
        component(path.name)
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise KitError('MISSING', f"Не найден путь {path}") from None
    redirected = (stat.S_ISLNK(info.st_mode) or
                  getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(not redirected and path.resolve(strict=True) == path,
            f"Перенаправление пути {path}")
    if directory:
        require(stat.S_ISDIR(info.st_mode), f"Ожидалась папка {path}")
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                f"Ожидался отдельный файл без дополнительных ссылок: {path}")
    return info


def writable(path, *, exclusive=False):
    """Probe replacement rights only after the CAD documents have been closed."""
    info = inspect_path(path)
    require(info.st_mode & stat.S_IWRITE and os.access(path, os.W_OK),
            f"Файл недоступен для записи: {path}", 'READ_ONLY')
    if exclusive and os.name == 'nt':
        import pywintypes
        import win32con
        import win32file
        try:
            handle = win32file.CreateFile(
                str(path), win32con.GENERIC_READ | win32con.GENERIC_WRITE | win32con.DELETE,
                0, None, win32con.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
        except pywintypes.error as exc:
            raise KitError('BUSY', f"Не удалось получить доступ для замены файла {path}: {exc}") from exc
        handle.Close()


def vacant(path):
    require(inspect_path(path, directory=True, missing=True) is None
            and all(p.name.casefold() != path.name.casefold() for p in path.parent.iterdir()),
            f"Имя уже занято: {path}", 'EXISTS')


def check_files(files, *, creating=False):
    require(type(files) is dict and len(files) >= 2 and isinstance(files.get('root'), Path),
            "Не указаны файлы сборки и звеньев.")
    folder = files['root'].parent
    inspect_path(folder.parent, directory=True)
    if creating:
        vacant(folder)
    else:
        inspect_path(folder, directory=True)
    names = set()
    for role, path in files.items():
        require(type(role) is str and role and role == role.strip() and '\0' not in role
                and isinstance(path, Path) and path.parent == folder, f"Путь звена {role}: {path}")
        name = component(path.name).casefold()
        ext = '.a3d' if role == 'root' else '.m3d'
        require(name.endswith(ext) and name[:-len(ext)].strip(' .') and name not in names,
                f"Неверное или повторное имя документа {path}")
        names.add(name)
    return folder


def file_set(parent: Path, name: str, suffixes: dict[str, str]) -> dict[str, Path]:
    """Preview only. Suffixes are display labels for the members, without extensions."""
    require(type(suffixes) is dict and 'root' not in suffixes, "Ожидались суффиксы звеньев.")
    folder = parent/component(name)
    files = {role: folder/f'{name} — {component(label)}.m3d' for role, label in suffixes.items()}
    files['root'] = folder/f'{name}.a3d'
    check_files(files, creating=True)
    return files


@contextmanager
def lock(folder: Path):
    """Hold across the whole command. Kernel cleanup also covers a killed helper."""
    inspect_path(folder, directory=True)
    if os.name == 'nt':
        import pywintypes
        import win32con
        import win32file
        try:
            handle = win32file.CreateFile(
                str(folder/'.razvertka.lock'), win32con.GENERIC_WRITE, 0, None,
                win32con.CREATE_NEW,
                win32con.FILE_ATTRIBUTE_TEMPORARY | win32con.FILE_FLAG_DELETE_ON_CLOSE, None)
        except pywintypes.error as exc:
            raise KitError('BUSY', f"Не удалось занять папку {folder}: {exc}") from exc
        try:
            yield
        finally:
            handle.Close()
    else:
        import fcntl
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise KitError('BUSY', f"Папка занята: {folder}") from exc
            yield
        finally:
            os.close(fd)
