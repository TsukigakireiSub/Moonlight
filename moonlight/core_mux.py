from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .media import identify
from .tools import explain_rc, parse_ffmpeg_seconds, run, run_stream, signed


def norm_kind(raw):
    k = (raw or "").strip().lower()
    if k.startswith("video"):
        return "video"
    if k.startswith("audio"):
        return "audio"
    if k.startswith("subt"):
        return "subtitle"
    return k

VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".mkv", ".avi", ".ts", ".flv", ".webm",
              ".rmvb", ".wmv", ".m2ts", ".mpg", ".mpeg"}
AUDIO_EXTS = {".aac", ".m4a", ".mp3", ".flac", ".wav", ".ac3", ".eac3",
              ".dts", ".opus", ".ogg", ".wma", ".aiff", ".mka", ".truehd"}
SUB_EXTS = {".ass", ".ssa", ".srt", ".vtt", ".sup", ".idx", ".sub"}
ALL_EXTS = VIDEO_EXTS | AUDIO_EXTS | SUB_EXTS


def unique_path(path):
    p = Path(path)
    if not p.exists():
        return p
    stem, suffix = p.stem, p.suffix
    n = 1
    while True:
        cand = p.with_name(f"{stem} ({n}){suffix}")
        if not cand.exists():
            return cand
        n += 1


class Track:

    def __init__(self, file_path, tid, kind="", codec=""):
        self.file_path = str(file_path)
        self.tid = tid
        self.kind = norm_kind(kind)
        self.codec = codec
        self.enabled = True
        self.name = ""
        self.language = ""
        self.default_track = False
        self.forced = False
        self.delay_ms = 0

    def summary(self):
        k = {"video": "视频", "audio": "音频", "subtitle": "字幕"}.get(self.kind, "其他")
        return f"{k} {self.codec}"

    @classmethod
    def from_mkvmerge(cls, file_path, tr):
        t = cls(file_path, tr.get("id", 0), tr.get("type", ""), tr.get("codec", ""))
        props = tr.get("properties") or {}
        t.language = props.get("language", "") or ""
        t.name = (props.get("track_name") or "")
        t.default_track = bool(props.get("default_track"))
        t.forced = bool(props.get("forced_track"))
        return t


def scan_tracks(mkvmerge, file_path):
    return scan_tracks_ex(mkvmerge, file_path)[0]


def scan_tracks_ex(mkvmerge, file_path):
    from .media import title_of

    data = identify(mkvmerge, file_path)
    tracks = []
    for tr in data.get("tracks") or []:
        tracks.append(Track.from_mkvmerge(file_path, tr))
    return tracks, title_of(data)


def collect_media(paths):
    from .core_cover import natural_key

    out, seen = [], set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            items = sorted(
                [q for q in p.iterdir() if q.is_file() and q.suffix.lower() in ALL_EXTS],
                key=lambda x: natural_key(x.name),
            )
        elif p.is_file() and p.suffix.lower() in ALL_EXTS:
            items = [p]
        else:
            continue
        for it in items:
            try:
                key = str(it.resolve()).lower()
            except Exception:
                key = str(it).lower()
            if key not in seen:
                seen.add(key)
                out.append(it)
    return out


def build_mkvmerge_cmd(mkvmerge, tracks, output_path,
                       no_chapters=False, no_global_tags=False,
                       no_track_tags=False, title=None,
                       chapters_file="", keep_attachments=True,
                       attach_files=None):
    cmd = [mkvmerge, "-o", str(output_path)]

    if no_global_tags:
        cmd.append("--no-global-tags")
    if no_track_tags:
        cmd.append("--no-track-tags")
    if title is not None:
        cmd += ["--title", title]

    if chapters_file:
        cmd += ["--chapters", str(chapters_file)]
    for extra in (attach_files or []):
        cmd += ["--attach-file", str(extra)]

    per_file = []
    if no_chapters and not chapters_file:
        per_file.append("--no-chapters")
    if not keep_attachments:
        per_file.append("--no-attachments")

    order = []
    groups = {}
    for t in tracks:
        if t.file_path not in groups:
            groups[t.file_path] = []
            order.append(t.file_path)
        groups[t.file_path].append(t)

    for fp in order:
        grp = groups[fp]
        wanted = [t for t in grp if t.enabled]
        if not wanted:
            continue

        cmd += per_file

        kept_kinds = {t.kind for t in wanted}
        for kind, flag in (("video", "-D"), ("audio", "-A"), ("subtitle", "-S")):
            if kind not in kept_kinds:
                cmd.append(flag)

        for kind, flag in (("video", "-d"), ("audio", "-a"), ("subtitle", "-s")):
            ids = [str(t.tid) for t in wanted if t.kind == kind]
            if ids:
                cmd += [flag, ",".join(ids)]
            elif kind in kept_kinds:
                cmd += [flag, ""]

        for t in wanted:
            cmd += ["--track-name", f"{t.tid}:{t.name}"]
            if t.language:
                cmd += ["--language", f"{t.tid}:{t.language}"]
            cmd += ["--default-track-flag",
                    f"{t.tid}:{'1' if t.default_track else '0'}"]
            cmd += ["--forced-display-flag",
                    f"{t.tid}:{'1' if t.forced else '0'}"]
            if t.delay_ms:
                cmd += ["--sync", f"{t.tid}:{t.delay_ms}"]

        cmd.append(fp)
    return cmd


def mux_mkv(tools, tracks, output_path, progress=None, **opts):
    mkvmerge = tools.get("mkvmerge")
    if not mkvmerge:
        return False, "找不到 mkvmerge，请到「设置」里指定路径"
    if not tracks:
        return False, "没有可封装的轨道"
    if not any(t.enabled for t in tracks):
        return False, "所有轨道都被取消了，没有内容可封装"

    out = unique_path(output_path)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        return False, f"无法创建输出目录：{out.parent}"

    cmd = build_mkvmerge_cmd(mkvmerge, tracks, str(out), **opts)
    state = {"pct": 0}

    def on_line(line, is_err):
        if is_err or not progress:
            return
        m = re.search(r"Progress:\s*(\d+)%", line)
        if m:
            state["pct"] = int(m.group(1))
            progress(state["pct"], f"正在封装 {state['pct']}%")
        elif "cue entries" in line:
            progress(99, "正在写入索引…")

    if progress:
        progress(0, "正在封装 0%")
    rc, out_s, err = run_stream(cmd, on_line=on_line, timeout=7200)

    if rc == 1:
        if out.is_file() and out.stat().st_size > 0:
            warn = "\n".join([ln for ln in (out_s + err).splitlines()
                              if "Warning" in ln or "警告" in ln][:3])
            return True, str(out) + (f"\n{warn}" if warn else "")
        return False, f"封装失败：{explain_rc(rc, err)}"
    if rc != 0:
        return False, f"封装失败：{explain_rc(rc, err)}"
    if not out.is_file():
        return False, "封装结束但没有生成输出文件"
    if progress:
        progress(100, "封装完成")
    return True, str(out)


def _media_duration(tools, path):
    ffprobe = tools.get("ffprobe")
    if not ffprobe or not path:
        return 0.0
    rc, out, _ = run([ffprobe, "-v", "error", "-show_entries",
                      "format=duration", "-of",
                      "default=nw=1:nk=1", str(path)], timeout=60)
    if rc != 0:
        return 0.0
    try:
        return float((out or "").strip().splitlines()[0])
    except (ValueError, IndexError):
        return 0.0


def mux_mp4(tools, video_path, audio_path, output_path, subtitle_path="",
            progress=None, copy_sub=False):
    ffmpeg = tools.get("ffmpeg")
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not video_path and not audio_path:
        return False, "至少要选择一个视频或音频文件"
    if video_path and not os.path.isfile(video_path):
        return False, "视频文件不存在"
    if audio_path and not os.path.isfile(audio_path):
        return False, "音频文件不存在"

    cmd = [ffmpeg, "-hide_banner", "-y"]
    idx = 0
    v_idx = a_idx = s_idx = None
    if video_path:
        cmd += ["-i", str(video_path)]
        v_idx = idx
        idx += 1
    if audio_path:
        cmd += ["-i", str(audio_path)]
        a_idx = idx
        idx += 1
    if subtitle_path and os.path.isfile(subtitle_path):
        cmd += ["-i", str(subtitle_path)]
        s_idx = idx
        idx += 1

    if v_idx is not None:
        cmd += ["-map", f"{v_idx}:v:0", "-c:v", "copy"]
    if a_idx is not None:
        cmd += ["-map", f"{a_idx}:a:0", "-c:a", "copy"]
    elif v_idx is not None:
        cmd += ["-map", f"{v_idx}:a?", "-c:a", "copy"]
    if s_idx is not None:
        cmd += ["-map", f"{s_idx}:0", "-c:s", "mov_text"]

    out = unique_path(output_path)
    cmd += ["-map_metadata", "0", "-map_chapters", "0",
            "-progress", "pipe:1", "-nostats", str(out)]

    dur = _media_duration(tools, video_path or audio_path)

    def on_line(line, is_err):
        sec = parse_ffmpeg_seconds(line)
        if sec is None or not progress:
            return
        if dur > 0:
            pct = max(0, min(99, int(sec / dur * 100)))
            progress(pct, f"正在封装 {pct}%")
        else:
            progress(None, f"已封装 {int(sec // 60):02d}:{int(sec % 60):02d}")

    if progress:
        progress(0, "正在封装 0%")
    rc, _, err = run_stream(cmd, on_line=on_line, timeout=7200)
    if rc != 0:
        return False, f"封装失败：{explain_rc(rc, err)}"
    if not out.is_file():
        return False, "封装结束但没有生成输出文件"
    if progress:
        progress(100, "封装完成")
    return True, str(out)


def mux_mp4_multitrack(tools, video_path, audio_paths, output_path, progress=None):
    ffmpeg = tools.get("ffmpeg")
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not video_path or not os.path.isfile(video_path):
        return False, "请选择有效的视频文件"

    cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video_path)]
    for a in audio_paths:
        cmd += ["-i", str(a)]
    cmd += ["-map", "0:v:0", "-c:v", "copy"]
    for i in range(len(audio_paths)):
        cmd += ["-map", f"{i + 1}:a:0"]
    out = unique_path(output_path)
    cmd += ["-c:a", "copy", "-map_metadata", "0", "-map_chapters", "0",
            str(out)]

    if progress:
        progress(None, "正在封装…")
    rc, _, err = run(cmd, timeout=7200)
    if rc != 0:
        return False, f"封装失败：{explain_rc(rc, err)}"
    if progress:
        progress(100, "封装完成")
    return True, str(out)
