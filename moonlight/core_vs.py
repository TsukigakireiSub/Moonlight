from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

_lock = threading.Lock()
_core = None
_error = ""
_loaded_dir = ""

PLUGINS = ("LSMASHSource", "tivtc", "VSFilterMod", "assrender")


def vs_dir():
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    p = base / "tools" / "VapourSynth"
    return str(p) if (p / "vapoursynth.pyd").is_file() else ""


def available():
    return bool(vs_dir())


def version():
    global _error
    core = _load()
    if core is None:
        return ""
    try:
        major = int(core.version_number())
        return f"R{major}" if major else ""
    except Exception as e:
        _error = f"读取版本失败：{e}"
        return ""


def reload():
    global _core, _error, _loaded_dir
    _lock.acquire()
    try:
        _core = None
        _error = ""
        _loaded_dir = ""
    finally:
        _lock.release()


def _load():
    global _core, _error, _loaded_dir
    d = vs_dir()
    if not d:
        _error = "随程序分发的 VapourSynth 缺失"
        return None
    if _core is not None and _loaded_dir == d:
        return _core
    try:
        if d not in sys.path:
            sys.path.insert(0, d)
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(d)
        import vapoursynth as vs
        core = vs.core
        pdir = Path(d) / "plugins"
        for name in PLUGINS:
            dll = pdir / f"{name}.dll"
            if not dll.is_file():
                continue
            try:
                core.std.LoadPlugin(path=str(dll))
            except Exception:
                pass
        _core = core
        _loaded_dir = d
        _error = ""
        return core
    except Exception as e:
        _error = str(e)
        _core = None
        return None


def last_error():
    return _error


def index_file(job):
    return Path(str(job.input_path) + ".lwi")


def drop_index(job):
    p = getattr(job, "_vs_lwi_new", "")
    if not p:
        return
    job._vs_lwi_new = ""
    try:
        os.remove(p)
    except OSError:
        pass


def script(job):
    with _lock:
        core = _load()
    if core is None:
        raise RuntimeError(_error or "VapourSynth 加载失败")

    lwi = index_file(job)
    existed = lwi.is_file()

    clip = core.lsmas.LWLibavSource(job.input_path)
    if not existed and lwi.is_file():
        job._vs_lwi_new = str(lwi)

    if job.start > 0 or job.end > job.start > 0:
        first = int(round(job.start * _fps(clip)))
        last = clip.num_frames - 1
        if job.end > job.start > 0:
            last = min(last, int(round(job.end * _fps(clip))) - 1)
        if last >= first >= 0:
            clip = core.std.Trim(clip, first=first, last=last)
    if getattr(job, "deinterlace", False):
        clip = core.tivtc.TFM(clip, order=-1, mode=1, PP=5, slow=2,
                              chroma=False)
        clip = core.tivtc.TDecimate(clip, mode=1, cycle=5)

    w = getattr(job, "width", 0) or 0
    h = getattr(job, "height", 0) or 0
    if w or h:
        nw = int(w) if w else round(clip.width * (int(h) / clip.height))
        nh = int(h) if h else round(clip.height * (int(w) / clip.width))
        nw -= nw % 2
        nh -= nh % 2
        if (nw, nh) != (clip.width, clip.height):
            clip = core.resize.Lanczos(clip, width=nw, height=nh)

    fps_txt = (getattr(job, "fps", "") or "").strip()
    if fps_txt:
        num, _, den = fps_txt.partition("/")
        try:
            fnum = int(num)
            fden = int(den or 1)
            if fnum > 0 and fden > 0:
                clip = core.std.AssumeFPS(clip, fpsnum=fnum, fpsden=fden)
        except ValueError:
            pass

    depth = getattr(job, "output_depth", 8) or 8
    if clip.format.bits_per_sample != depth:
        import vapoursynth as vs
        target = {8: vs.YUV420P8, 10: vs.YUV420P10}.get(depth)
        if target is not None and clip.format.color_family == vs.YUV:
            clip = core.resize.Bicubic(clip, format=target)

    sub = getattr(job, "sub_path", "") or ""
    if getattr(job, "hardsub", False) and sub and Path(sub).is_file():
        if getattr(job, "vsfiltermod", False):
            clip = core.vsfm.TextSubMod(clip, file=sub)
        else:
            clip = core.assrender.TextSub(clip, file=sub)
    return core, clip


def _fps(clip):
    num, den = clip.fps.numerator, clip.fps.denominator
    return float(num) / float(den or 1)


def _chroma(fmt):
    n = (fmt.name or "").upper()
    sub = "420"
    for c in ("444", "422", "411", "410", "420"):
        if c in n:
            sub = c
            break
    depth = fmt.bits_per_sample
    if depth <= 8:
        return f"{sub}jpeg" if sub == "420" else sub
    return f"{sub}p{depth}"


def write_y4m(clip, fp, stop=None, on_frame=None):
    fps = clip.fps
    fps_txt = (f"{fps.numerator}:{fps.denominator}"
               if fps.denominator else f"{fps.numerator}:1")
    fmt = clip.format
    head = (f"YUV4MPEG2 W{clip.width} H{clip.height} F{fps_txt} "
            f"Ip A1:1 C{_chroma(fmt)}\n")
    fp.write(head.encode("ascii"))
    planes = fmt.num_planes
    n = 0
    for i in range(clip.num_frames):
        if stop is not None and stop.is_set():
            break
        frame = clip.get_frame(i)
        fp.write(b"FRAME\n")
        for p in range(planes):
            fp.write(frame[p])
        n += 1
        if on_frame:
            on_frame(n)
    return n
