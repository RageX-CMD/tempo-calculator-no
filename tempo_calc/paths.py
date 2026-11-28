from __future__ import annotations

from typing import TextIO

import atexit
import faulthandler
import logging
import platform
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import IO
import contextlib

_PACKAGE_ROOT = Path(__file__).resolve().parent
_REPO_ROOT = _PACKAGE_ROOT.parent


def _writable_dir() -> Path:
    """Folder next to the entry script or .exe when frozen with PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return _REPO_ROOT


def _resource_dir() -> Path:
    """Folder that contains bundled data (dbtempo.sql, CSV files)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return _REPO_ROOT


USER_SETTINGS_PATH = _writable_dir() / "user_settings.json"
CUSTOM_PACKS_PATH = _writable_dir() / "custom_packs.json"
REGIONS_PATH = _resource_dir() / "regions.json"
DEFAULT_SQLITE_DUMP_PATH = _resource_dir() / "dbtempo.sql"
LOG_DIR = _writable_dir() / "logs"
LOG_KEEP_RUNS = 20
DEFAULT_REGION_ID = "eu"
logger = logging.getLogger("tempo_optimizer")
_FAULTHANDLER_STREAM: IO[str] | None = None
_FAULTHANDLER_ATEXIT_REGISTERED = False

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None

try:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, filedialog, simpledialog, ttk
except ImportError:
    tk = None  # type: ignore
    messagebox = None  # type: ignore
    scrolledtext = None  # type: ignore
    filedialog = None  # type: ignore
    simpledialog = None  # type: ignore
    ttk = None  # type: ignore


def _prune_old_logs() -> None:
    """EN: Keep only the newest LOG_KEEP_RUNS log files so the folder cannot grow forever.

    DE: Behält nur die neuesten LOG_KEEP_RUNS Logdateien, damit der Ordner nicht endlos wächst.
    """
    try:
        log_files = sorted(LOG_DIR.glob("run_*.log"), key=lambda path: path.name)
        for stale in log_files[:-LOG_KEEP_RUNS]:
            stale.unlink(missing_ok=True)
    except OSError:
        pass


def _setup_logging(verbose: bool = False, console_stream: TextIO | None = None) -> Path | None:
    """EN: Write a fresh log file for every run and mirror it to the console.

    Also enables faulthandler and installs exception hooks, so a hard crash during the
    optimization (segfault, MemoryError, uncaught exception in the GUI worker thread)
    still leaves a traceback behind in the log file.

    DE: Legt für jeden Programmlauf eine neue Logdatei an und spiegelt sie auf die Konsole.

    Aktiviert außerdem faulthandler und die Exception-Hooks, damit auch ein harter Absturz
    während der Optimierung (Segfault, Speicherüberlauf, unbehandelter Fehler im
    GUI-Hintergrund-Thread) noch einen Traceback in der Logdatei hinterlässt.
    """
    log_path: Path | None = None
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    console = logging.StreamHandler(console_stream if console_stream is not None else sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(console)

    try:
        LOG_DIR.mkdir(exist_ok=True)
        log_path = LOG_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(threadName)-12s %(message)s", datefmt="%H:%M:%S")
        )
        logger.addHandler(file_handler)
        # Low-level crashes bypass Python exception handling, so let faulthandler append
        # the C-level stack to the same log file. Keep the handle so it is closed at exit.
        global _FAULTHANDLER_STREAM
        if _FAULTHANDLER_STREAM is not None:
            try:
                faulthandler.disable()
                _FAULTHANDLER_STREAM.close()
            except Exception:
                pass
            _FAULTHANDLER_STREAM = None
        _FAULTHANDLER_STREAM = open(log_path, "a", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(file=_FAULTHANDLER_STREAM)
        global _FAULTHANDLER_ATEXIT_REGISTERED
        if not _FAULTHANDLER_ATEXIT_REGISTERED:
            atexit.register(_close_faulthandler_stream)
            _FAULTHANDLER_ATEXIT_REGISTERED = True
        _prune_old_logs()
    except OSError as exc:
        logger.warning("Could not create log file: %s", exc)

    def _log_uncaught(exc_type: type[BaseException], exc_value: BaseException, exc_traceback) -> None:
        """EN: Log an exception that nobody handled, then fall back to the default hook."""
        logger.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    sys.excepthook = _log_uncaught

    def _log_thread_exception(args: threading.ExceptHookArgs) -> None:
        """EN: Log an exception that killed a background thread (e.g. the optimizer worker)."""
        if args.exc_value is None:
            logger.critical("Uncaught exception in thread %s", getattr(args.thread, "name", "?"))
            return
        logger.critical(
            "Uncaught exception in thread %s",
            getattr(args.thread, "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = _log_thread_exception

    logger.info("Log file: %s", log_path if log_path else "(none)")
    logger.debug("Python %s on %s", sys.version.split()[0], platform.platform())
    return log_path


def _close_faulthandler_stream() -> None:
    """EN: Close the faulthandler log stream opened by _setup_logging."""
    global _FAULTHANDLER_STREAM
    if _FAULTHANDLER_STREAM is None:
        return
    with contextlib.suppress(Exception):
        faulthandler.disable()
    with contextlib.suppress(Exception):
        _FAULTHANDLER_STREAM.close()
    _FAULTHANDLER_STREAM = None
