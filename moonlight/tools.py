from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path


IS_WIN = os.name == "nt"


def _decode(raw):
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def run(cmd, timeout=3600, cwd=None):
    kwargs = {}
    if IS_WIN:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000
    try:
        p = subprocess.run(
            [str(c) for c in cmd],
            capture_output=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            cwd=cwd,
            **kwargs,
        )
        rc, out, err = p.returncode, _decode(p.stdout), _decode(p.stderr)
        return rc, out, err
    except subprocess.TimeoutExpired:
        return -1, "", f"命令执行超时（{timeout} 秒）"
    except FileNotFoundError:
        return -2, "", f"找不到程序：{cmd[0]}"
    except Exception as e:
        from . import logbook
        logbook.exception("无法启动：%s", cmd[0])
        return -3, "", f"无法启动：{e}"


def iter_lines(stream):
    buf = b""
    while True:
        try:
            chunk = stream.read1(4096)
        except (ValueError, OSError):
            break
        if not chunk:
            break
        buf += chunk
        while True:
            pos = min([i for i in (buf.find(b"\r"), buf.find(b"\n"))
                       if i >= 0], default=-1)
            if pos < 0:
                break
            line = buf[:pos].decode("utf-8", "replace")
            buf = buf[pos + 1:]
            if line.strip():
                yield line
    tail = buf.decode("utf-8", "replace") if buf else ""
    if tail.strip():
        yield tail


def run_stream(cmd, on_line=None, timeout=7200, cwd=None):
    kwargs = {}
    if IS_WIN:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000
    try:
        p = subprocess.Popen(
            [str(c) for c in cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            cwd=cwd,
            **kwargs,
        )
    except FileNotFoundError:
        return -2, "", f"找不到程序：{cmd[0]}"
    except Exception as e:
        from . import logbook
        logbook.exception("无法启动：%s", cmd[0])
        return -3, "", f"无法启动：{e}"

    out_parts, err_parts = [], []

    def drain(stream, parts, is_err):
        for line in iter_lines(stream):
            parts.append(line)
            if on_line:
                try:
                    on_line(line, is_err)
                except Exception:
                    pass

    th = threading.Thread(target=drain, args=(p.stdout, out_parts, False),
                          daemon=True)
    te = threading.Thread(target=drain, args=(p.stderr, err_parts, True),
                          daemon=True)
    th.start()
    te.start()
    try:
        rc = p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        return -1, "", f"命令执行超时（{timeout} 秒）"
    finally:
        th.join(timeout=3)
        te.join(timeout=3)
    return rc, "\n".join(out_parts), "\n".join(err_parts)


def signed(rc):
    return rc - 2 ** 32 if rc >= 2 ** 31 else rc


RC_HINTS = {
    -1: "执行超时，编码大文件时可能只是比较慢",
    -2: "找不到程序文件，请到「设置」里确认路径",
    -3: "程序无法启动，可能被杀毒软件拦截",
    -9: "进程被强制结束，多见于杀毒软件拦截",
    -13: "没有权限写入输出文件或读取源文件",
    -22: "参数不被接受，可能是版本不匹配",
    -28: "磁盘空间不足",
    -36: "文件名过长，请把文件移到层级较浅的目录",
}


def explain_rc(rc, err=""):
    n = signed(rc)
    hint = RC_HINTS.get(n, "")
    tail = "\n".join([ln for ln in (err or "").strip().splitlines() if ln][-6:])
    head = f"返回码 {n}"
    if hint:
        head += f"（{hint}）"
    return f"{head}\n{tail}" if tail else head


TOOL_SPECS = {
    "ffmpeg": ("FFmpeg", "ffmpeg.exe"),
    "ffprobe": ("FFprobe", "ffprobe.exe"),
    "x264": ("x264", "x264.exe"),
    "x265": ("x265", "x265.exe"),
    "mkvmerge": ("mkvmerge", "mkvmerge.exe"),
    "mkvextract": ("mkvextract", "mkvextract.exe"),
    "mkvpropedit": ("mkvpropedit", "mkvpropedit.exe"),
    "MP4Box": ("MP4Box", "MP4Box.exe"),
}

BUNDLE_DIRS = ("encoder", "tools", "bin")

TOOL_SUBDIRS = ("ffmpeg", "MKVToolNix", "MP4Box", "tools")


def _bases():
    out = []
    if getattr(sys, "frozen", False):
        out.append(Path(sys.executable).parent)
    out.append(Path(__file__).resolve().parent.parent)
    mp = getattr(sys, "_MEIPASS", None)
    if mp:
        out.append(Path(mp))
    return out


def find_bundled(exe_name):
    for b in _bases():
        for sub in BUNDLE_DIRS:
            p = b / sub / exe_name
            if p.is_file():
                return str(p)
        p = b / exe_name
        if p.is_file():
            return str(p)
        for sub in BUNDLE_DIRS:
            for sub2 in TOOL_SUBDIRS:
                p = b / sub / sub2 / exe_name
                if p.is_file():
                    return str(p)
    return ""


def bundled_tools():
    out = {}
    for key, (_label, exe) in TOOL_SPECS.items():
        out[key] = find_bundled(exe)
    if not out.get("ffprobe") and out.get("ffmpeg"):
        sib = Path(out["ffmpeg"]).with_name("ffprobe.exe")
        out["ffprobe"] = str(sib) if sib.is_file() else ""
    if out.get("mkvmerge"):
        d = Path(out["mkvmerge"]).parent
        for key, exe in (("mkvextract", "mkvextract.exe"),
                         ("mkvpropedit", "mkvpropedit.exe")):
            if not out.get(key) and (d / exe).is_file():
                out[key] = str(d / exe)
    return out


def bundled_dir():
    for b in _bases():
        for sub in ("encoder", "tools"):
            if (b / sub).is_dir():
                return str(b)
    return ""


def find_tool(exe_name):
    for b in _bases():
        for sub in BUNDLE_DIRS:
            p = b / sub / exe_name
            if p.is_file():
                return str(p)
    for b in _bases():
        p = b / exe_name
        if p.is_file():
            return str(p)
        for sub in BUNDLE_DIRS:
            for sub2 in TOOL_SUBDIRS:
                p = b / sub / sub2 / exe_name
                if p.is_file():
                    return str(p)
    return ""


def resolve_tools(overrides=None):
    overrides = overrides or {}
    out = {}
    for key, (_label, exe) in TOOL_SPECS.items():
        custom = (overrides.get(key) or "").strip()
        if custom and Path(custom).is_file():
            out[key] = custom
        else:
            out[key] = find_tool(exe)
    if not out.get("ffprobe") and out.get("ffmpeg"):
        sib = Path(out["ffmpeg"]).with_name("ffprobe.exe")
        if sib.is_file():
            out["ffprobe"] = str(sib)
    if out.get("mkvmerge"):
        d = Path(out["mkvmerge"]).parent
        for key, exe in (("mkvextract", "mkvextract.exe"),
                         ("mkvpropedit", "mkvpropedit.exe")):
            if not out.get(key) and (d / exe).is_file():
                out[key] = str(d / exe)
    return out


_VER_PATTERNS = {
    "ffmpeg": re.compile(r"ffmpeg version (\S+)"),
    "ffprobe": re.compile(r"ffprobe version (\S+)"),
    "x264": re.compile(r"x264 (\d+\.\d+\.\d+)", re.I),
    "x265": re.compile(r"HEVC encoder version (\S+)"),
    "mkvmerge": re.compile(r"mkvmerge v(\S+)"),
    "mkvextract": re.compile(r"mkvextract v(\S+)"),
    "mkvpropedit": re.compile(r"mkvpropedit v(\S+)"),
    "MP4Box": re.compile(r"MP4Box - GPAC version (\S+)"),
}

_VER_ARGS = {
    "ffmpeg": ["-version"],
    "ffprobe": ["-version"],
    "x264": ["--version"],
    "x265": ["--version"],
    "mkvmerge": ["--version"],
    "mkvextract": ["--version"],
    "mkvpropedit": ["--version"],
    "MP4Box": ["-version"],
}


_VER_CACHE = {}
_VER_CACHE_LOADED = False
_VER_CACHE_DIRTY = [False]


def _ver_cache_path():
    try:
        return config_path().with_name("versions.json")
    except Exception:
        return None


def _load_ver_cache():
    global _VER_CACHE_LOADED
    if _VER_CACHE_LOADED:
        return
    _VER_CACHE_LOADED = True
    p = _ver_cache_path()
    if p is None:
        return
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return
    for k, v in raw.items():
        if isinstance(v, list) and len(v) == 5 and isinstance(v[4], str):
            _VER_CACHE[(v[0], v[1], v[2], v[3])] = v[4]


def _save_ver_cache():
    p = _ver_cache_path()
    if p is None or not _VER_CACHE_DIRTY[0]:
        return
    data = {f"{k[0]}|{k[1]}|{k[2]}|{k[3]}": [k[0], k[1], k[2], k[3], v]
            for k, v in _VER_CACHE.items()}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
        _VER_CACHE_DIRTY[0] = False
    except OSError:
        pass


def probe_version(key, exe, use_cache=True):
    if not exe or not Path(exe).is_file():
        return ""
    ck = None
    if use_cache:
        _load_ver_cache()
        try:
            st = os.stat(exe)
            ck = (key, os.path.normcase(str(Path(exe).resolve())),
                  st.st_size, st.st_mtime_ns)
            got = _VER_CACHE.get(ck)
            if got is not None:
                return got
        except OSError:
            ck = None
    args = _VER_ARGS.get(key, ["--version"])
    rc, out, err = run([exe] + args, timeout=20)
    text = (out or "") + "\n" + (err or "")
    got = ""
    pat = _VER_PATTERNS.get(key)
    if pat:
        m = pat.search(text)
        if m:
            got = m.group(1)
    if not got:
        for line in text.splitlines():
            if line.strip():
                got = line.strip()[:60]
                break
    if ck is not None:
        _VER_CACHE[ck] = got
        _VER_CACHE_DIRTY[0] = True
        _save_ver_cache()
    return got


_HEALTH_CACHE = {}
_HEALTH_CACHE_LOADED = False
_HEALTH_CACHE_DIRTY = [False]


def _health_cache_path():
    try:
        return config_path().with_name("tool_health.json")
    except Exception:
        return None


def _health_cache_key(key, exe):
    try:
        st = os.stat(exe)
        return (key, os.path.normcase(str(Path(exe).resolve())),
                st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _load_health_cache():
    global _HEALTH_CACHE_LOADED
    if _HEALTH_CACHE_LOADED:
        return
    _HEALTH_CACHE_LOADED = True
    p = _health_cache_path()
    if p is None:
        return
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return
    for v in raw.values():
        if (isinstance(v, list) and len(v) == 8 and isinstance(v[4], bool)
                and isinstance(v[5], str) and isinstance(v[6], str)
                and isinstance(v[7], list)):
            _HEALTH_CACHE[(v[0], v[1], v[2], v[3])] = (
                v[4], v[5], v[6], [str(x) for x in v[7]])


def _save_health_cache():
    p = _health_cache_path()
    if p is None or not _HEALTH_CACHE_DIRTY[0]:
        return
    data = {}
    for k, v in _HEALTH_CACHE.items():
        data[f"{k[0]}|{k[1]}|{k[2]}|{k[3]}"] = [
            k[0], k[1], k[2], k[3], bool(v[0]), v[1], v[2], list(v[3])]
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
        _HEALTH_CACHE_DIRTY[0] = False
    except OSError:
        pass


def cached_health(key, exe):
    if not exe:
        return None
    _load_health_cache()
    ck = _health_cache_key(key, exe)
    if ck is None:
        return None
    got = _HEALTH_CACHE.get(ck)
    if got is None:
        return None
    return got[0], got[1], got[2], list(got[3])


_DEAD_RC = {3221225662: "缺少依赖的 dll"}


def _pe_imports(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    if len(data) < 0x40 or data[:2] != b"MZ":
        return []
    try:
        off = int.from_bytes(data[0x3C:0x40], "little")
        if data[off:off + 4] != b"PE\0\0":
            return []
        coff = off + 4
        nsec = int.from_bytes(data[coff + 2:coff + 4], "little")
        optsz = int.from_bytes(data[coff + 16:coff + 18], "little")
        opt = coff + 20
        magic = int.from_bytes(data[opt:opt + 2], "little")
        ddoff = opt + (112 if magic == 0x20B else 96)
        imp_rva = int.from_bytes(data[ddoff + 8:ddoff + 12], "little")
        if not imp_rva:
            return []
        sec = opt + optsz
        secs = []
        for i in range(nsec):
            b = sec + i * 40
            va = int.from_bytes(data[b + 12:b + 16], "little")
            size = int.from_bytes(data[b + 8:b + 12], "little")
            raw = int.from_bytes(data[b + 20:b + 24], "little")
            secs.append((va, size, raw))

        def rva2off(rva):
            for va, size, raw in secs:
                if va <= rva < va + max(size, 1):
                    return raw + (rva - va)
            return -1

        base = rva2off(imp_rva)
        if base < 0:
            return []
        out = []
        for i in range(256):
            ent = base + i * 20
            if ent + 20 > len(data):
                break
            name_rva = int.from_bytes(data[ent + 12:ent + 16], "little")
            if not name_rva:
                break
            o = rva2off(name_rva)
            if o < 0:
                break
            end = data.find(b"\0", o, o + 260)
            if end < 0:
                break
            name = data[o:end].decode("ascii", "ignore").lower()
            if name and name not in out:
                out.append(name)
        return out
    except Exception:
        return []


_SYS_DLL = re.compile(
    r"^(kernel32|kernelbase|user32|advapi32|shell32|ole32|oleaut32|gdi32|"
    r"comctl32|comdlg32|shlwapi|ws2_32|winmm|version|ntdll|"
    r"vcruntime140|vcruntime140_1|msvcp140|ucrtbase|mscoree|setupapi|"
    r"crypt32|secur32|bcrypt|dwmapi|uxtheme|winspool|imm32|rpcrt4|"
    r"iphlpapi|netapi32|psapi|dbghelp|authz|mpr|wintrust|winhttp|wininet|"
    r"userenv|shell32|shcore|propsys|msvcrt|msimg32|opengl32)"
)


def _pe_missing(exe, folder=None, depth=6):
    folder = Path(folder if folder else Path(exe).parent)
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    sys_dirs = [Path(root) / "System32", Path(root) / "SysWOW64", Path(root)]

    miss = []
    seen = set()
    queue = [(Path(exe), depth)]
    while queue:
        cur, left = queue.pop(0)
        for name in _pe_imports(cur):
            if name in seen:
                continue
            seen.add(name)
            if _SYS_DLL.match(name) or name.startswith("api-ms-win"):
                continue
            local = folder / name
            if local.is_file():
                if left > 0:
                    queue.append((local, left - 1))
                continue
            if any((d / name).is_file() for d in sys_dirs):
                continue
            miss.append(name)
    return miss


def probe_health(key, exe, folder=None, use_cache=True):
    if not exe or not Path(exe).is_file():
        name = Path(exe).name if exe else ""
        return False, "", "找不到程序文件", [name]
    ck = _health_cache_key(key, exe)
    if use_cache and ck is not None:
        got = cached_health(key, exe)
        if got is not None:
            return got
    folder = Path(folder if folder else Path(exe).parent)
    miss = _pe_missing(exe, folder)
    if miss:
        why = "缺少 " + "、".join(miss[:3]) + (" 等文件" if len(miss) > 3 else "")
        result = (False, "", why, miss)
        if ck is not None:
            _HEALTH_CACHE[ck] = result
            _HEALTH_CACHE_DIRTY[0] = True
            _save_health_cache()
        return result

    rc, out, err = run([exe] + _VER_ARGS.get(key, ["--version"]), timeout=20)
    text = (out or "") + "\n" + (err or "")
    ver = ""
    pat = _VER_PATTERNS.get(key)
    if pat:
        m = pat.search(text)
        if m:
            ver = m.group(1)
    if rc == 0 and ver:
        result = (True, ver, "", [])
    elif not text.strip():
        why = _DEAD_RC.get(rc) or f"启动失败（退出码 {rc}）"
        result = (False, ver, why, [])
    elif rc == 0:
        result = (True, ver, "", [])
    else:
        first = ""
        for line in text.splitlines():
            if line.strip():
                first = line.strip()[:80]
                break
        result = (False, ver, first or f"退出码 {rc}", [])
    if ck is not None:
        _HEALTH_CACHE[ck] = result
        _HEALTH_CACHE_DIRTY[0] = True
        _save_health_cache()
    return result


def config_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = Path(base) / "Moonlight"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path.home()
    return d / "config.json"


def load_config():
    p = config_path()
    if p.is_file():
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_config(data):
    try:
        p = config_path()
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def ffprobe_json(ffprobe, path):
    if not ffprobe:
        return {}
    rc, out, _err = run([
        ffprobe, "-v", "error", "-hide_banner",
        "-print_format", "json",
        "-show_format", "-show_streams", "-show_chapters",
        str(path),
    ], timeout=120)
    if rc != 0 or not out.strip():
        return {}
    try:
        return json.loads(out)
    except Exception:
        return {}


def stream_label(st, index=None):
    t = st.get("codec_type", "?")
    codec = st.get("codec_name", "?")
    if t == "video":
        w, h = st.get("width"), st.get("height")
        extra = f" {w}x{h}" if w and h else ""
        if st.get("disposition", {}).get("attached_pic"):
            extra += " [封面]"
        return f"视频 {codec}{extra}"
    if t == "audio":
        ch = st.get("channels")
        lang = (st.get("tags") or {}).get("language", "")
        extra = f" {ch}ch" if ch else ""
        if lang:
            extra += f" [{lang}]"
        return f"音频 {codec}{extra}"
    if t == "subtitle":
        lang = (st.get("tags") or {}).get("language", "")
        title = (st.get("tags") or {}).get("title", "")
        extra = " ".join(x for x in (lang, title) if x)
        return f"字幕 {codec}" + (f" [{extra}]" if extra else "")
    return f"{t} {codec}"


def human_size(n):
    try:
        n = float(n)
    except Exception:
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "-"


def human_time(sec):
    try:
        sec = float(sec)
    except Exception:
        return "--:--"
    if sec < 0:
        return "--:--"
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_ffmpeg_seconds(line):
    line = (line or "").strip()
    if not (line.startswith("out_time_ms=") or line.startswith("out_time_us=")):
        return None
    try:
        us = int(line.split("=", 1)[1])
    except ValueError:
        return None
    if us < 0:
        return None
    return us / 1000000.0


def parse_ffmpeg_progress(line, total_sec):
    done = parse_ffmpeg_seconds(line)
    if done is None:
        return None
    if total_sec and total_sec > 0:
        return max(0.0, min(100.0, done / total_sec * 100.0))
    return None


def parse_ffmpeg_time(line):
    m = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", line)
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)
