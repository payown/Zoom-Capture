"""Confinement for service-owned daily logs, shared by the writer and dashboard."""

import os
import stat
from logging.handlers import RotatingFileHandler
from pathlib import Path

from file_manager import checked_root, is_alias


def log_directory(folder, *, create=False):
    path = Path(folder)
    if not path.is_absolute() or path == Path(path.anchor) or ".." in path.parts:
        raise OSError("Configure an absolute service log directory.")
    if any(is_alias(part) for part in (path, *path.parents)):
        raise OSError("A link or junction blocks the configured log directory.")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return checked_root(path)


def check_log_entry(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise PermissionError("Log entries must be regular, singly linked files.")
    return info


def open_log_file(path, *, append=False):
    log_directory(path.parent)
    check_log_entry(path)
    flags = os.O_APPEND | os.O_WRONLY | os.O_CREAT if append else os.O_RDONLY
    flags |= (
        getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    fd = os.open(path, flags, 0o600)
    try:
        log_directory(path.parent)
        entry = check_log_entry(path)
        actual = os.fstat(fd)
        if entry is None or actual.st_nlink != 1 or not os.path.samestat(entry, actual):
            raise PermissionError("The selected log file changed during open.")
        if append:
            return os.fdopen(fd, "a", encoding="utf-8")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


class DailyLogHandler(RotatingFileHandler):
    def _open(self):
        return open_log_file(Path(self.baseFilename), append=True)

    def check_rotation(self):
        path = Path(self.baseFilename)
        log_directory(path.parent)
        check_log_entry(path)
        for index in range(1, self.backupCount + 1):
            check_log_entry(path.with_name(f"{path.name}.{index}"))

    def doRollover(self):
        self.check_rotation()
        super().doRollover()
