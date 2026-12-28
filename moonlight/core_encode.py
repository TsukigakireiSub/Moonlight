from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from .tools import explain_rc, parse_ffmpeg_time, run, signed
from . import core_vs


X264_PRESETS = ["ultrafast", "superfast", "veryfast", "faster", "fast",
                "medium", "slow", "slower", "veryslow", "placebo"]
X265_PRESETS = ["ultrafast", "superfast", "veryfast", "faster", "fast",
                "medium", "slow", "slower", "veryslow", "placebo"]

X264_TEMPLATE = ("--crf {crf} --preset {preset} --profile high "
                 "--deblock 1:1 --keyint 360 --min-keyint 1 "
                 "--aq-strength 0.6 --psy-rd 0.4:0")

X265_TEMPLATE = ("--crf {crf} --preset {preset} "
                 "--deblock 0:0 --keyint 360 --min-keyint 1 "
                 "--colorprim bt709 --transfer bt709 --colormatrix bt709")


def x264_args(crf=22, preset="slow", extra="", output_depth=8):
    args = ["--crf", str(crf), "--preset", preset,
            "--output-depth", str(output_depth)]
    if extra.strip():
        args += shlex.split(extra, posix=False)
    return args


def x265_args(crf=20, preset="slow", extra="", output_depth=10):
    args = ["--crf", str(crf), "--preset", preset,
            "-D", str(output_depth)]
    if extra.strip():
        args += shlex.split(extra, posix=False)
    return args


_ENCODER_ONLY_OPTS = {
    "demuxer", "input", "output", "output-depth", "output-csp",
    "frames", "seek", "quiet", "verbose", "no-progress", "progress",
    "pass", "stats", "threads", "sar", "stitchable", "qpfile",
}

_FFMPEG_DIRECT_OPTS = {"crf", "preset", "profile", "level", "tune", "qp"}


def native_to_ffmpeg_params(extra="", codec="libx264"):
    try:
        tokens = shlex.split(extra, posix=False)
    except ValueError:
        return []

    direct = []
    params = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok.startswith("--"):
            i += 1
            continue
        name = tok[2:]
        val = ""
        if i + 1 < len(tokens) and not tokens[i + 1].startswith("--"):
            val = tokens[i + 1]
            i += 1
        i += 1

        if name in _ENCODER_ONLY_OPTS:
            continue
        if name in _FFMPEG_DIRECT_OPTS and val:
            direct += [f"-{name}", val]
            continue
        if not val:
            params.append(name)
        else:
            params.append(f"{name}={val.replace(':', ',')}")

    out = list(direct)
    if params:
        out += ["-x264-params" if codec == "libx264" else "-x265-params",
                ":".join(params)]
    return out


def _now_tag():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SUBTITLE_EXTS = {".ass", ".ssa", ".srt", ".vtt", ".sup"}


def _esc_filter_path(p):
    s = str(p).replace("\\", "/")
    s = s.replace(":", "\\:").replace("'", "\\'")
    return s


def subtitle_filter(sub_path):
    ext = Path(sub_path).suffix.lower()
    name = "ass" if ext in (".ass", ".ssa") else "subtitles"
    return f"{name}='{_esc_filter_path(sub_path)}'"


def _probe_start(tools, video_path):
    ffprobe = tools.get("ffprobe")
    if not ffprobe:
        return 0.0
    rc, out, _ = run([ffprobe, "-v", "error", "-select_streams", "v:0",
                      "-show_entries", "stream=start_time",
                      "-of", "default=nw=1", video_path], timeout=30)
    if rc != 0:
        return 0.0
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("start_time="):
            continue
        try:
            return float(line.split("=", 1)[1])
        except ValueError:
            continue
    return 0.0


def _frame_clock(fps, start=0.0):
    try:
        rate = Fraction(str(fps).strip())
    except (ValueError, ZeroDivisionError):
        return None
    if rate <= 0:
        return None
    num, den = rate.numerator, rate.denominator
    k = max(1, -(-10000 // num))
    tb_den = num * k
    start_ticks = round(float(start) * tb_den) if start and start > 0 else 0
    return tb_den, den * k, start_ticks


def _frame_grid_filter(clock):
    tb_den, frame_ticks, _ = clock
    return f"settb=1/{tb_den},setpts=N*{frame_ticks}"


def build_hardsub_filter(sub_path, video_filter="", fonts_dir="", start=0.0,
                         fps=""):
    parts = []
    if video_filter.strip():
        parts.append(video_filter.strip())
    clock = _frame_clock(fps, start) if fps else None
    if clock:
        parts.append(_frame_grid_filter(clock))
    elif start > 0:
        parts.append("setpts=PTS-STARTPTS")
    f = subtitle_filter(sub_path)
    if fonts_dir and Path(fonts_dir).is_dir():
        f = f + f":fontsdir='{_esc_filter_path(fonts_dir)}'"
    parts.append(f)
    if clock:
        if clock[2]:
            parts.append(f"setpts=PTS+{clock[2]}")
    elif start > 0:
        parts.append(f"setpts=PTS+{start}/TB")
    return ",".join(parts)


class EncodeJob:

    def __init__(self):
        self.input_path = ""
        self.output_path = ""
        self.encoder = "ffmpeg"
        self.codec = "libx264"
        self.crf = 22
        self.preset = "slow"
        self.extra_args = ""
        self.output_depth = 8
        self.width = 0
        self.height = 0
        self.fps = ""
        self.sub_path = ""
        self.hardsub = True
        self.fonts_dir = ""
        self.deinterlace = False
        self.vsfiltermod = False
        self.audio_input = ""
        self.audio_mode = "copy"
        self.audio_codec = "aac"
        self.audio_bitrate = "192k"
        self.audio_level = 6
        self.audio_channels = "source"
        self.start = 0.0
        self.end = 0.0
        self.container = "mp4"


_ENCODER_EXTS = (".exe",)


def _win_suspend(pid, suspend=True):
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        ntdll = ctypes.WinDLL("ntdll")
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x0800, False, wintypes.DWORD(pid))
        if not handle:
            return False
        try:
            fn = ntdll.NtSuspendProcess if suspend else ntdll.NtResumeProcess
            return fn(wintypes.HANDLE(handle)) == 0
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))
    except Exception:
        return False


def _kill_tree(pid):
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,
                           creationflags=0x08000000)
            return
        except Exception:
            pass
    try:
        os.kill(pid, 9)
    except Exception:
        pass


class EncodeControl:

    def __init__(self):
        self._lock = threading.Lock()
        self._stop = False
        self._pause = False
        self._procs = []

    def attach(self, proc):
        with self._lock:
            self._procs.append(proc)
        if self._stop:
            _kill_tree(proc.pid)

    def detach(self, proc):
        with self._lock:
            try:
                self._procs.remove(proc)
            except ValueError:
                pass

    def stop(self):
        with self._lock:
            self._stop = True
            self._pause = False
            procs = list(self._procs)
        for p in procs:
            if p.poll() is None:
                _win_suspend(p.pid, False)
                _kill_tree(p.pid)

    def pause(self):
        with self._lock:
            if self._stop or self._pause:
                return
            self._pause = True
            procs = list(self._procs)
        for p in procs:
            if p.poll() is None:
                _win_suspend(p.pid, True)

    def resume(self):
        with self._lock:
            if not self._pause:
                return
            self._pause = False
            procs = list(self._procs)
        for p in procs:
            if p.poll() is None:
                _win_suspend(p.pid, False)

    def stopped(self):
        return self._stop

    def paused(self):
        return self._pause and not self._stop

    def wait(self):
        while self._pause and not self._stop:
            threading.Event().wait(0.05)


LOSSLESS_AUDIO = ("flac",)


def audio_args(job):
    if job.audio_mode == "copy":
        args = ["-c:a", "copy"]
    elif job.audio_codec in LOSSLESS_AUDIO:
        args = ["-c:a", job.audio_codec,
                "-compression_level", str(int(job.audio_level))]
    else:
        args = ["-c:a", job.audio_codec, "-b:a", job.audio_bitrate]
    if job.audio_channels == "stereo":
        args += ["-ac", "2"]
    return args


def _video_filter(job):
    parts = []
    if job.width and job.height:
        parts.append(f"scale={job.width}:{job.height}:flags=lanczos")
    elif job.width:
        parts.append(f"scale={job.width}:-2:flags=lanczos")
    elif job.height:
        parts.append(f"scale=-2:{job.height}:flags=lanczos")
    if job.fps.strip():
        parts.append(f"fps={job.fps.strip()}")
    return ",".join(parts)


def build_ffmpeg_encode_cmd(tools, job):
    ffmpeg = tools["ffmpeg"]
    cmd = [ffmpeg, "-hide_banner", "-y"]
    if job.start > 0:
        cmd += ["-ss", f"{job.start:.3f}"]
    cmd += ["-i", job.input_path]
    if job.end > job.start > 0:
        cmd += ["-t", f"{job.end - job.start:.3f}"]

    next_idx = 1
    audio_idx = None
    if job.audio_input and Path(job.audio_input).is_file():
        audio_idx = next_idx
        next_idx += 1
        cmd += ["-i", job.audio_input]

    sub_input_idx = None
    if job.sub_path and Path(job.sub_path).is_file() and not job.hardsub:
        sub_input_idx = next_idx
        cmd += ["-i", job.sub_path]

    cmd += ["-map", "0:v:0"]
    vf = _video_filter(job)
    grid_fps = ""
    grid_start = 0.0
    clock = None
    if job.codec in ("libx264", "libx265") and not _vs_active(job):
        grid_fps = job.fps.strip() or _probe_fps(tools, job.input_path)
        if grid_fps:
            grid_start = _probe_start(tools, job.input_path)
            clock = _frame_clock(grid_fps, grid_start)
    if job.hardsub and job.sub_path and Path(job.sub_path).is_file():
        if not grid_start:
            grid_start = _probe_start(tools, job.input_path)
        vf = build_hardsub_filter(job.sub_path, vf, job.fonts_dir, grid_start,
                                  fps=grid_fps)
    elif clock:
        parts = [vf] if vf else []
        parts.append(_frame_grid_filter(clock))
        if clock[2]:
            parts.append(f"setpts=PTS+{clock[2]}")
        vf = ",".join(parts)
    if vf:
        cmd += ["-vf", vf]

    if job.codec == "copy":
        cmd += ["-c:v", "copy"]
    else:
        cmd += ["-c:v", job.codec]
        if job.codec in ("libx264", "libx265"):
            cmd += ["-crf", str(job.crf), "-preset", job.preset]
            if clock:
                cmd += ["-enc_time_base", f"1/{clock[0]}"]
            else:
                cmd += ["-enc_time_base", "demux"]
            if job.output_depth > 8:
                cmd += ["-pix_fmt", "yuv420p10le"]
            extra = native_to_ffmpeg_params(job.extra_args, job.codec)
            if job.codec == "libx265":
                params = "log-level=error"
                if "-x265-params" in extra:
                    pos = extra.index("-x265-params")
                    if pos + 1 < len(extra):
                        params += ":" + extra[pos + 1]
                        del extra[pos:pos + 2]
                extra = extra + ["-x265-params", params]
            cmd += extra
        elif job.extra_args.strip():
            cmd += shlex.split(job.extra_args, posix=False)

    if audio_idx is not None:
        cmd += ["-map", f"{audio_idx}:a:0"] + audio_args(job)
    else:
        cmd += ["-map", "0:a:0?"] + audio_args(job)

    if sub_input_idx is not None:
        cmd += ["-map", f"{sub_input_idx}:0", "-c:s", "ass" if job.container == "mkv" else "mov_text"]

    cmd += ["-map_metadata", "0", "-map_chapters", "0",
            "-metadata", f"creation_time={_now_tag()}",
            job.output_path]
    return cmd


def _probe_fps(tools, video_path):
    ffprobe = tools.get("ffprobe")
    if not ffprobe:
        return ""
    rc, out, _ = run([ffprobe, "-v", "error", "-select_streams", "v:0",
                      "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                      "-of", "default=nw=1", video_path], timeout=60)
    if rc != 0 or not out.strip():
        return ""
    got = {}
    for line in out.splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        val = val.strip()
        if val and val not in ("0/0", "N/A"):
            got[key.strip()] = val
    for key in ("avg_frame_rate", "r_frame_rate"):
        val = got.get(key)
        if not val:
            continue
        num, _, den = val.partition("/")
        try:
            if float(num) > 0 and float(den or 1) > 0:
                return val
        except ValueError:
            continue
    return ""


def build_pipe_encode_cmd(tools, job, tmp_video="", fps=""):
    ffmpeg = tools["ffmpeg"]
    enc = tools.get(job.encoder) or ""
    if not enc:
        raise RuntimeError(f"找不到 {job.encoder}，请到「设置」里指定路径")

    dec = [ffmpeg, "-hide_banner", "-nostdin", "-y"]
    if job.start > 0:
        dec += ["-ss", f"{job.start:.3f}"]
    dec += ["-i", job.input_path]
    if job.end > job.start > 0:
        dec += ["-t", f"{job.end - job.start:.3f}"]
    dec += ["-map", "0:v:0"]
    vf = _video_filter(job)
    if job.hardsub and job.sub_path and Path(job.sub_path).is_file():
        start = _probe_start(tools, job.input_path)
        vf = build_hardsub_filter(job.sub_path, vf, job.fonts_dir, start)
    if vf:
        dec += ["-vf", vf]
    lock_fps = fps or _probe_fps(tools, job.input_path)
    if lock_fps:
        dec += ["-r", str(lock_fps)]
    if job.output_depth > 8:
        dec += ["-strict", "-1", "-pix_fmt", "yuv420p10le"]
    else:
        dec += ["-pix_fmt", "yuv420p"]
    dec += ["-f", "yuv4mpegpipe", "-"]

    if job.encoder == "x264":
        eargs = x264_args(job.crf, job.preset, job.extra_args, job.output_depth)
        enc_cmd = [enc, "--demuxer", "y4m"] + eargs + ["-", "-o", "-"]
    else:
        eargs = x265_args(job.crf, job.preset, job.extra_args, job.output_depth)
        enc_cmd = [enc, "--y4m", "--log-level", "error"] + eargs + ["-", "-o", "-"]

    raw_fmt = "h264" if job.encoder == "x264" else "hevc"
    mux = [ffmpeg, "-hide_banner", "-y"]
    if fps:
        mux += ["-r", fps]
    mux += ["-f", raw_fmt, "-i", "-", "-c:v", "copy",
            "-tag:v", "avc1" if job.encoder == "x264" else "hvc1",
            "-avoid_negative_ts", "make_zero",
            tmp_video or job.output_path]
    return dec, enc_cmd, mux


def _remux_cmd(tools, job, tmp_video):
    ffmpeg = tools["ffmpeg"]
    cmd = [ffmpeg, "-hide_banner", "-y", "-i", tmp_video]
    if job.start > 0:
        cmd += ["-ss", f"{job.start:.3f}"]
    cmd += ["-i", job.input_path]
    if job.end > job.start > 0:
        cmd += ["-t", f"{job.end - job.start:.3f}"]

    next_idx = 2
    audio_idx = None
    if job.audio_input and Path(job.audio_input).is_file():
        audio_idx = next_idx
        next_idx += 1
        cmd += ["-i", job.audio_input]

    sub_idx = None
    if job.sub_path and Path(job.sub_path).is_file() and not job.hardsub:
        sub_idx = next_idx
        next_idx += 1
        cmd += ["-i", job.sub_path]

    cmd += ["-map", "0:v:0", "-c:v", "copy"]
    if job.container == "mp4":
        cmd += ["-tag:v", "avc1" if job.encoder == "x264" else "hvc1"]
    if audio_idx is not None:
        cmd += ["-map", f"{audio_idx}:a:0"] + audio_args(job)
    else:
        cmd += ["-map", "1:a:0?"] + audio_args(job)

    if sub_idx is not None:
        cmd += ["-map", f"{sub_idx}:0",
                "-c:s", "ass" if job.container == "mkv" else "mov_text"]

    cmd += ["-map_metadata", "1", "-map_chapters", "1",
            "-metadata", f"creation_time={_now_tag()}",
            "-shortest", job.output_path]
    return cmd


def _vs_active(job):
    if getattr(job, "deinterlace", False):
        return core_vs.available()
    sub = getattr(job, "sub_path", "") or ""
    if (getattr(job, "vsfiltermod", False) and getattr(job, "hardsub", False)
            and sub and Path(sub).is_file()):
        return core_vs.available()
    return False


def _vs_y4m_reader(clip, control, sink, on_progress, total):
    box = []

    def work():
        try:
            fps = clip.fps
            rate = (float(fps.numerator) / float(fps.denominator or 1)
                    if fps.denominator else 0.0)

            def tick(n):
                if on_progress and rate > 0:
                    secs = n / rate
                    pct = max(0.0, min(95.0, n / max(clip.num_frames, 1) * 95.0))
                    on_progress(pct, f"正在处理 {secs:.0f} / {total:.0f} 秒")

            core_vs.write_y4m(clip, sink, stop=_StopFlag(control), on_frame=tick)
        except Exception as e:
            box.append(e)
        finally:
            try:
                sink.close()
            except Exception:
                pass

    th = threading.Thread(target=work, daemon=True)
    th.start()
    return th, box


def _clip_fps(clip):
    fps = clip.fps
    if not fps.denominator:
        return ""
    return f"{fps.numerator}/{fps.denominator}"


class _StopFlag:

    def __init__(self, control):
        self._control = control

    def is_set(self):
        return bool(self._control and self._control.stopped())


def run_job(tools, job, on_progress=None, control=None):
    if not tools.get("ffmpeg"):
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not os.path.isfile(job.input_path):
        return False, "输入文件不存在"
    if job.hardsub and job.sub_path and not Path(job.sub_path).is_file():
        return False, "字幕文件不存在"

    out_dir = Path(job.output_path).parent
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        return False, f"无法创建输出目录：{out_dir}"

    control = control or EncodeControl()
    if job.encoder == "ffmpeg":
        return _run_single(tools, job, on_progress, control)
    return _run_pipe(tools, job, on_progress, control)


def _run_single(tools, job, on_progress, control):
    cmd = build_ffmpeg_encode_cmd(tools, job)
    if on_progress:
        on_progress(None, "开始编码…")
    duration = _total_duration(tools, job)
    if not _vs_active(job):
        return _stream_ffmpeg(cmd, job, on_progress, control, duration)
    return _run_single_vs(tools, job, cmd, on_progress, control, duration)


def _vs_input_cmd(tools, job, cmd):
    burned = bool(getattr(job, "hardsub", False)
                  and (getattr(job, "sub_path", "") or ""))
    out = []
    i = 0
    n = len(cmd)
    while i < n:
        if cmd[i] == "-i" and i + 1 < n and cmd[i + 1] == job.input_path:
            out += ["-f", "yuv4mpegpipe", "-i", "-"]
            i += 2
            continue
        if cmd[i] in ("-ss", "-t") and i + 1 < n:
            i += 2
            continue
        if cmd[i] == "-vf" and i + 1 < n:
            if not burned:
                keep = [x for x in cmd[i + 1].split(",")
                        if x.startswith(("ass=", "subtitles="))]
                if keep:
                    out += ["-vf", ",".join(keep)]
            i += 2
            continue
        out.append(cmd[i])
        i += 1
    return out


def _run_single_vs(tools, job, cmd, on_progress, control, duration):
    try:
        _core, clip = core_vs.script(job)
    except Exception as e:
        return False, f"压制失败：VapourSynth 处理出错 —— {e}"
    cmd = _vs_input_cmd(tools, job, cmd)
    kwargs = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000
    r_fd, w_fd = os.pipe()
    log = tempfile.TemporaryFile()
    try:
        p = subprocess.Popen([str(c) for c in cmd], stdin=r_fd,
                             stdout=subprocess.DEVNULL,
                             stderr=log, **kwargs)
    except Exception as e:
        os.close(r_fd)
        os.close(w_fd)
        log.close()
        return False, f"无法启动 ffmpeg：{e}"
    os.close(r_fd)
    sink = os.fdopen(w_fd, "wb", buffering=1 << 20)
    th, box = _vs_y4m_reader(clip, control, sink, on_progress, duration)
    control.attach(p)
    try:
        while p.poll() is None:
            if control.stopped():
                _kill_tree(p.pid)
                break
            control.wait()
            threading.Event().wait(0.04)
        th.join(timeout=30)
        if control.stopped():
            return False, "已取消"
        if box:
            return False, f"压制失败：VapourSynth 处理出错 —— {box[0]}"
        if p.returncode != 0:
            return False, f"压制失败：{explain_rc(p.returncode, _log_text(log))}"
        if not Path(job.output_path).is_file():
            return False, "压制结束但没有生成输出文件"
        if on_progress:
            on_progress(100, "压制完成")
        return True, job.output_path
    finally:
        control.detach(p)
        try:
            sink.close()
        except Exception:
            pass
        try:
            log.close()
        except Exception:
            pass
        core_vs.drop_index(job)


def _run_pipe(tools, job, on_progress, control):
    tmp_fd, tmp_video = tempfile.mkstemp(
        prefix="._ml_v_", suffix=".mp4",
        dir=str(Path(job.output_path).parent))
    os.close(tmp_fd)
    fps = _probe_fps(tools, job.input_path)
    use_vs = _vs_active(job)
    vs_clip = None
    if use_vs:
        try:
            _core, vs_clip = core_vs.script(job)
        except Exception as e:
            return False, f"压制失败：VapourSynth 处理出错 —— {e}"
        fps = _clip_fps(vs_clip) or fps
    dec, enc_cmd, mux = build_pipe_encode_cmd(tools, job, tmp_video, fps)
    if use_vs:
        dec = None

    total = _total_duration(tools, job)
    kwargs = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000

    logs = [tempfile.TemporaryFile() for _ in range(3)]
    procs = []
    tail = []
    vs_th = None
    vs_box = []
    try:
        if on_progress:
            on_progress(0, "开始解码…")
        if use_vs:
            r_fd, w_fd = os.pipe()
            p2 = subprocess.Popen([str(c) for c in enc_cmd],
                                  stdin=r_fd,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  **kwargs)
            os.close(r_fd)
            sink = os.fdopen(w_fd, "wb", buffering=1 << 20)
            vs_th, vs_box = _vs_y4m_reader(vs_clip, control, sink,
                                           on_progress, total)
            p1 = None
            procs = [p2]
        else:
            p1 = subprocess.Popen([str(c) for c in dec],
                                  stdout=subprocess.PIPE, stderr=logs[0],
                                  stdin=subprocess.DEVNULL, **kwargs)
            p2 = subprocess.Popen([str(c) for c in enc_cmd], stdin=p1.stdout,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  **kwargs)
            procs = [p1, p2]
        p3 = subprocess.Popen([str(c) for c in mux], stdin=p2.stdout,
                              stdout=subprocess.DEVNULL, stderr=logs[2],
                              **kwargs)
        procs.append(p3)
        for _p in procs:
            control.attach(_p)

        if p1 is not None and p1.stdout:
            p1.stdout.close()
        if p2.stdout:
            p2.stdout.close()

        total_frames = 0
        if total > 0 and fps:
            try:
                num, _, den = str(fps).partition("/")
                rate = float(num) / float(den or 1)
                if rate > 0:
                    total_frames = int(round(total * rate))
            except Exception:
                total_frames = 0

        def _emit(line):
            line = (line or "").strip()
            if not line:
                return
            tail.append(line)
            if len(tail) > 40:
                tail.pop(0)
            if not on_progress:
                return
            m = re.search(r"(\d+)\s+frames:", line)
            if not m:
                return
            done = int(m.group(1))
            bits = []
            fm = re.search(r":\s*([\d.]+)\s*fps", line)
            if fm:
                bits.append(f"{fm.group(1)} fps")
            sm = re.search(r"([\d.]+)\s*kb/s", line)
            if sm:
                bits.append(f"{sm.group(1)} kb/s")
            if total_frames > 0:
                pct = max(0.0, min(95.0, done / total_frames * 95.0))
                secs = done / (total_frames / max(total, 1e-6))
                eta = _eta_text(secs, total)
                if eta:
                    bits.append(eta)
                extra = ("　" + "　".join(bits)) if bits else ""
                on_progress(pct, f"正在编码 {secs:.0f} / {total:.0f} 秒{extra}")
            else:
                extra = ("　" + "　".join(bits)) if bits else ""
                on_progress(None, f"已编码 {done} 帧{extra}")

        def reader():
            buf = b""
            while True:
                try:
                    chunk = p2.stderr.read1(4096)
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
                    _emit(buf[:pos].decode("utf-8", "replace"))
                    buf = buf[pos + 1:]
            _emit(buf.decode("utf-8", "replace"))

        th = threading.Thread(target=reader, daemon=True)
        th.start()

        rc = 0
        for p in procs:
            while p.poll() is None:
                if control.stopped():
                    for q in procs:
                        if q.poll() is None:
                            _kill_tree(q.pid)
                    return False, "已取消"
                control.wait()
                threading.Event().wait(0.04)
            if p.returncode != 0 and rc == 0:
                rc = p.returncode
                for q in procs:
                    if q.poll() is None:
                        _kill_tree(q.pid)

        th.join(timeout=5)
        if vs_th is not None:
            vs_th.join(timeout=30)
        if vs_box:
            return False, f"压制失败：VapourSynth 处理出错 —— {vs_box[0]}"
        if rc != 0:
            return False, f"压制失败：{_pipe_failure(procs, tail, logs)}"

        if on_progress:
            on_progress(96, "正在合并音轨…")
        if control.stopped():
            return False, "已取消"
        rc2, _, err2 = _run_remux(tools, _remux_cmd(tools, job, tmp_video),
                                  control)
        if rc2 != 0:
            return False, f"压制失败：{explain_rc(rc2, err2)}"
        if not Path(job.output_path).is_file():
            return False, "压制结束但没有生成输出文件"
        if on_progress:
            on_progress(100, "压制完成")
        return True, job.output_path
    except Exception as e:
        for q in procs:
            try:
                if q.poll() is None:
                    q.kill()
            except Exception:
                pass
        return False, f"压制过程出错：{e}"
    finally:
        for _p in procs:
            control.detach(_p)
        for f in logs:
            try:
                f.close()
            except Exception:
                pass
        try:
            if os.path.isfile(tmp_video):
                os.remove(tmp_video)
        except OSError:
            pass
        core_vs.drop_index(job)


def _total_duration(tools, job):
    if job.end > job.start:
        return float(job.end - job.start)
    ffprobe = tools.get("ffprobe")
    if not ffprobe:
        return 0.0
    rc, out, _ = run([ffprobe, "-v", "error", "-show_entries",
                      "format=duration", "-of",
                      "default=nw=1:nk=1", job.input_path], timeout=60)
    if rc != 0:
        return 0.0
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def _log_text(f):
    try:
        f.seek(0)
        return f.read().decode("utf-8", "replace")
    except Exception:
        return ""


def _tail_lines(text, n=4):
    return "\n".join([ln for ln in (text or "").strip().splitlines() if ln][-n:])


def _read_logs(logs):
    texts = [_log_text(f) for f in logs]
    return "".join(t for t in texts if t.strip())


def _pipe_failure(procs, tail, logs):
    if len(procs) >= 3:
        names = ["解码（ffmpeg）", "编码（%s）" % _encoder_name(procs),
                 "落盘（ffmpeg）"]
        texts = [_log_text(logs[0]), "\n".join(tail), _log_text(logs[2])]
        enc_idx = 1
    else:
        names = ["编码（%s）" % _encoder_name(procs), "落盘（ffmpeg）"]
        texts = ["\n".join(tail), _log_text(logs[2])]
        enc_idx = 0

    passive = ("broken pipe", "does not contain any stream",
               "conversion failed", "error writing trailer")

    def is_passive(text):
        low = (text or "").lower()
        return any(k in low for k in passive)

    bad = [i for i, p in enumerate(procs) if p.returncode not in (0, None)]
    culprit = bad[0] if bad else 0
    for i in bad:
        if texts[i].strip() and not is_passive(texts[i]):
            culprit = i
            break

    rc = procs[culprit].returncode
    detail = texts[culprit] if culprit == enc_idx else _tail_lines(texts[culprit], 6)
    if culprit == enc_idx and detail:
        detail = _tail_lines(detail, 6)

    others = []
    for i, p in enumerate(procs):
        if i == culprit or p.returncode in (0, None):
            continue
        ln = _tail_lines(texts[i], 1)
        if ln:
            others.append(f"{names[i]}：{ln}")

    if culprit == enc_idx and signed(rc) == -1:
        low = (detail or "").lower()
        if "unknown option" in low or "unrecognized" in low:
            bad_opt = re.search(r"unknown option\s+-{1,2}\s*([A-Za-z][\w-]*)",
                                detail or "", re.I)
            if bad_opt:
                name = bad_opt.group(1)
                tip = (f"附加参数里的 --{name} 它不认识，"
                       f"请核对拼写（x264 是 --colorprim，不是 --colourprim）"
                       if name.lower().startswith("colour") else
                       f"附加参数里的 --{name} 它不认识，请核对拼写")
            else:
                tip = "附加参数里有它不认识的选项，请核对拼写"
            head = f"{names[enc_idx]} 不接受这些参数：{tip}"
            msg = f"{head}\n{detail}"
            if others:
                msg += "\n（另外两段也被连累中断：" + "；".join(others) + "）"
            return msg

    msg = f"{names[culprit]} {explain_rc(rc, detail)}"
    if others:
        msg += "\n（另外两段也被连累中断：" + "；".join(others) + "）"
    return msg


def _encoder_name(procs):
    try:
        exe = str(procs[1].args[0]) if isinstance(
            getattr(procs[1], "args", None), (list, tuple)) else ""
    except Exception:
        exe = ""
    low = exe.lower()
    if "x265" in low:
        return "x265"
    if "x264" in low:
        return "x264"
    return "编码器"


def _eta_text(done, total):
    if total <= 0 or done <= 0 or done >= total:
        return ""
    left = max(0.0, total - done)
    m, s = divmod(int(round(left)), 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"剩余 {h}:{m:02d}:{s:02d}"
    return f"剩余 {m:02d}:{s:02d}"


def _iter_lines(stream):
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


def _run_remux(tools, cmd, control):
    kwargs = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000
    log = tempfile.TemporaryFile()
    try:
        p = subprocess.Popen([str(c) for c in cmd],
                             stdout=subprocess.DEVNULL,
                             stderr=log,
                             stdin=subprocess.DEVNULL, **kwargs)
    except Exception as e:
        log.close()
        return -3, "", f"无法启动 ffmpeg：{e}"
    control.attach(p)
    try:
        while p.poll() is None:
            if control.stopped():
                _kill_tree(p.pid)
                return -9, "", "已取消"
            control.wait()
            threading.Event().wait(0.04)
        return p.returncode, "", _log_text(log)
    finally:
        control.detach(p)
        log.close()


def _stream_ffmpeg(cmd, job, on_progress, control, duration=0.0):
    kwargs = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = 0x08000000

    try:
        p = subprocess.Popen([str(c) for c in cmd],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE,
                             stdin=subprocess.DEVNULL, **kwargs)
    except Exception as e:
        return False, f"无法启动 ffmpeg：{e}"

    control.attach(p)
    tail = []
    if duration <= 0:
        duration = max(0.0, (job.end - job.start)) if job.end > job.start else 0.0
    try:
        for line in _iter_lines(p.stderr):
            while control.paused():
                control.wait()
                if control.stopped():
                    break
            if control.stopped():
                _kill_tree(p.pid)
                try:
                    os.remove(job.output_path)
                except Exception:
                    pass
                return False, "已取消"
            tail.append(line.rstrip())
            if len(tail) > 40:
                tail.pop(0)
            if on_progress:
                done = parse_ffmpeg_time(line)
                if done is not None:
                    bits = []
                    fm = re.search(r"\bfps=\s*([\d.]+)", line)
                    if fm:
                        bits.append(f"{fm.group(1)} fps")
                    sm = re.search(r"\bspeed=\s*([\d.]+)x", line)
                    if sm:
                        bits.append(f"{sm.group(1)}x 速度")
                    eta = _eta_text(done, duration)
                    if eta:
                        bits.append(eta)
                    extra = ("　" + "　".join(bits)) if bits else ""
                    if duration > 0:
                        pct = max(0.0, min(100.0, done / duration * 100.0))
                        on_progress(pct, f"已处理 {done:.0f} / {duration:.0f} 秒{extra}")
                    else:
                        on_progress(None, f"已处理 {done:.0f} 秒{extra}")
        p.wait()
    except Exception as e:
        return False, f"压制过程出错：{e}"
    finally:
        control.detach(p)

    if control.stopped():
        try:
            os.remove(job.output_path)
        except Exception:
            pass
        return False, "已取消"
    if p.returncode != 0:
        err = "\n".join(tail[-8:])
        return False, f"压制失败：{explain_rc(p.returncode, err)}"
    if not Path(job.output_path).is_file():
        return False, "压制结束但没有生成输出文件"
    if on_progress:
        on_progress(100, "编码完成")
    return True, job.output_path


SUB_LANG_PREF = (
    "chs", "sc", "zh-cn", "zh", "简", "简中", "简体", "中",
    "cht", "tc", "zh-tw", "繁", "繁中", "繁体",
    "chs&jpn", "cht&jpn", "sc&jp", "tc&jp", "zh&jp", "中&日",
    "jpn", "jp", "日", "日文",
    "eng", "en", "英", "英文",
)


def _sub_lang_tag(video_stem, sub_path):
    stem = Path(sub_path).stem
    if stem == video_stem:
        return ""
    if not stem.startswith(video_stem):
        return None
    tail = stem[len(video_stem):]
    if not tail or tail[0] not in "._- ":
        return None
    tag = tail.lstrip("._- ").strip().lower()
    return tag


def find_subtitles(video_path, exts=None):
    exts = exts or SUBTITLE_EXTS
    vp = Path(video_path)
    if not vp.stem:
        return []
    folder = vp.parent
    if not folder.is_dir():
        return []
    stem = vp.stem
    hits = []
    for f in folder.iterdir():
        if not f.is_file() or f.suffix.lower() not in exts:
            continue
        tag = _sub_lang_tag(stem, f)
        if tag is None:
            continue
        hits.append((f, tag))

    def rank(item):
        tag = item[1]
        if not tag:
            return (-1, "")
        low = tag.lower().replace("_", "-")
        for i, key in enumerate(SUB_LANG_PREF):
            if low == key:
                return (i, low)
        for i, key in enumerate(SUB_LANG_PREF):
            if key in low:
                return (len(SUB_LANG_PREF) + i, low)
        return (len(SUB_LANG_PREF) * 2, low)

    hits.sort(key=rank)
    return [(str(f), tag) for f, tag in hits]


def pick_subtitle_for(video_path):
    got = find_subtitles(video_path)
    return got[0][0] if got else ""


def scan_subtitles(folder):
    from .core_cover import natural_key, scan_folder

    return scan_folder(folder, SUBTITLE_EXTS)
