from __future__ import annotations

import faulthandler
import sys
import threading
import time
import traceback
from pathlib import Path

LOG_DIR_NAME = "log"
CRASH_PREFIX = "Crash_"

_state = {"ready": False, "dir": None, "fh": None}
_lock = threading.Lock()


def log_dir():
    if _state["dir"] is not None:
        return _state["dir"]
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    d = base / LOG_DIR_NAME
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path.home() / "Moonlight" / LOG_DIR_NAME
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    _state["dir"] = d
    return d


def _stamp():
    return time.strftime("%Y-%m-%d-%H-%M-%S")


def _unique_path():
    d = log_dir()
    stem = f"{CRASH_PREFIX}{_stamp()}"
    p = d / f"{stem}.txt"
    n = 1
    while p.exists():
        p = d / f"{stem}_{n}.txt"
        n += 1
    return p


def _header():
    try:
        from . import __version__ as ver
    except Exception:
        ver = "?"
    lines = [
        "Moonlight 崩溃报告",
        f"时间     : {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"版本     : {ver}",
        f"Python   : {sys.version.split()[0]}",
        f"打包运行 : {'是' if getattr(sys, 'frozen', False) else '否'}",
        f"程序路径 : {sys.executable}",
        f"工作目录 : {Path.cwd()}",
        f"系统     : {sys.platform}",
        "",
        "-" * 68,
        "",
    ]
    return "\n".join(lines)


def write_crash(text):
    try:
        path = _unique_path()
        path.write_text(_header() + text, encoding="utf-8", errors="replace")
        return path
    except Exception:
        return None


def _dump(prefix, exc_text):
    write_crash(f"{prefix}\n\n{exc_text}".rstrip() + "\n")


def setup():
    with _lock:
        if _state["ready"]:
            return
        _state["ready"] = True

    promote_faulthandler()
    _install_hooks()


def _install_hooks():

    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        _dump("主线程未捕获异常",
              "".join(traceback.format_exception(exc_type, exc, tb)))
        try:
            sys.__excepthook__(exc_type, exc, tb)
        except Exception:
            pass

    sys.excepthook = _hook

    def _thread_hook(args):
        if issubclass(args.exc_type, KeyboardInterrupt):
            return
        _dump(f"线程 {getattr(args.thread, 'name', '?')} 未捕获异常",
              "".join(traceback.format_exception(
                  args.exc_type, args.exc_value, args.exc_traceback)))

    threading.excepthook = _thread_hook

    try:
        import tempfile

        p = Path(tempfile.gettempdir()) / "moonlight_faulthandler.txt"
        fh = open(p, "w", encoding="utf-8")
        faulthandler.enable(file=fh, all_threads=True)
        _state["fh"] = (fh, p)
    except Exception:
        pass


def cleanup():
    item = _state.get("fh")
    if not item:
        return
    _state["fh"] = None
    fh, path = item
    try:
        faulthandler.disable()
    except Exception:
        pass
    try:
        fh.close()
    except Exception:
        pass
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


def promote_faulthandler():
    try:
        import tempfile

        p = Path(tempfile.gettempdir()) / "moonlight_faulthandler.txt"
        if not p.exists() or p.stat().st_size == 0:
            return None
        text = p.read_text(encoding="utf-8", errors="replace")
        p.unlink()
        return write_crash("C 层崩溃（faulthandler）\n\n" + text)
    except Exception:
        return None


def debug(msg, *args):
    pass


def info(msg, *args):
    pass


def warn(msg, *args):
    pass


def error(msg, *args):
    try:
        text = msg % args if args else str(msg)
    except Exception:
        text = f"{msg} {args}"
    _dump("错误", text + "\n")


def exception(msg, *args):
    try:
        text = msg % args if args else str(msg)
    except Exception:
        text = f"{msg} {args}"
    _dump(text, traceback.format_exc())
