from __future__ import annotations

import json
import os
from pathlib import Path

from .tools import ffprobe_json, run


def probe(ffprobe, path):
    data = ffprobe_json(ffprobe, path)
    if not data:
        return {}
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    vstream = next(
        (s for s in streams
         if s.get("codec_type") == "video"
         and not (s.get("disposition") or {}).get("attached_pic", 0)),
        None,
    )
    covers = [
        s for s in streams
        if s.get("codec_type") == "video"
        and (s.get("disposition") or {}).get("attached_pic", 0) == 1
    ]

    duration = 0.0
    for cand in (fmt.get("duration"), (vstream or {}).get("duration")):
        try:
            duration = float(cand)
            break
        except (TypeError, ValueError):
            continue

    size = 0
    try:
        size = int(fmt.get("size") or os.path.getsize(path))
    except (TypeError, ValueError, OSError):
        pass

    return {
        "path": str(path),
        "duration": duration,
        "width": int((vstream or {}).get("width") or 0),
        "height": int((vstream or {}).get("height") or 0),
        "size": size,
        "bitrate": fmt.get("bit_rate") or "",
        "format": fmt.get("format_name", ""),
        "format_long": fmt.get("format_long_name", ""),
        "streams": streams,
        "chapters": data.get("chapters") or [],
        "cover_count": len(covers),
        "cover_indexes": [s["index"] for s in covers],
        "has_video": vstream is not None,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "has_subtitle": any(s.get("codec_type") == "subtitle" for s in streams),
        "pix_fmt": (vstream or {}).get("pix_fmt", ""),
        "fps": _fps((vstream or {}).get("avg_frame_rate")
                    or (vstream or {}).get("r_frame_rate")),
    }


def _fps(text):
    try:
        if not text:
            return 0.0
        if "/" in str(text):
            a, b = str(text).split("/", 1)
            b = float(b)
            return float(a) / b if b else 0.0
        return float(text)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def subtitle_streams(info):
    return [s for s in info.get("streams", []) if s.get("codec_type") == "subtitle"]


def audio_streams(info):
    return [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]


def video_streams(info):
    return [s for s in info.get("streams", [])
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic", 0)]


def identify(mkvmerge, path):
    if not mkvmerge or not Path(path).is_file():
        return {}
    rc, out, _err = run([mkvmerge, "-J", str(path)], timeout=120)
    if not out.strip():
        return {}
    try:
        data = json.loads(out)
    except Exception:
        return {}
    if data.get("errors"):
        return data if data.get("tracks") else {}
    if data.get("chapters"):
        data["chapter_list"] = identify_chapters(mkvmerge, path)
    return data


def title_of(data):
    props = (data.get("container") or {}).get("properties") or {}
    return str(props.get("title") or "").strip()


def _timecode_to_ns(text):
    try:
        hh, mm, ss = text.strip().split(":")
        return int(round((int(hh) * 3600 + int(mm) * 60 + float(ss))
                         * 1_000_000_000))
    except Exception:
        return 0


def identify_chapters(mkvmerge, path):
    if not mkvmerge or not Path(path).is_file():
        return []
    exe = Path(mkvmerge).with_name(
        "mkvextract.exe" if os.name == "nt" else "mkvextract")
    if not exe.is_file():
        exe = Path(mkvmerge)
    rc, out, _err = run([str(exe), "chapters", "-s", str(path)], timeout=120)
    if rc != 0 or not out.strip():
        return []

    stamps = {}
    names = {}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("CHAPTER") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        body = key[len("CHAPTER"):]
        if body.endswith("NAME"):
            names[body[:-4]] = val.strip()
        elif body.endswith("LANGUAGE"):
            continue
        else:
            stamps[body] = val.strip()

    out_list = []
    keys = sorted(stamps, key=lambda k: stamps[k])
    for i, k in enumerate(keys):
        start = stamps[k]
        end = stamps[keys[i + 1]] if i + 1 < len(keys) else ""
        title = names.get(k) or f"第 {i + 1} 段"
        out_list.append({
            "title": title,
            "start_ns": _timecode_to_ns(start),
            "end_ns": _timecode_to_ns(end) if end else 0,
            "start_text": start,
            "end_text": end or "结束",
        })
    return out_list


def identify_many(mkvmerge, paths):
    return [identify(mkvmerge, p) for p in paths]


LANG_CHOICES = [
    ("中文", "zh chi zho"),
    ("粤语", "yue"),
    ("普通话", "cmn"),
    ("闽南语", "nan"),
    ("台语", "tai"),
    ("英语", "en eng"),
    ("日语", "ja jpn"),
    ("韩语", "ko kor"),
    ("法语", "fr fra fre"),
    ("德语", "de deu ger"),
    ("西班牙语", "es spa"),
    ("俄语", "ru rus"),
    ("意大利语", "it ita"),
    ("葡萄牙语", "pt por"),
    ("泰语", "th tha"),
    ("越南语", "vi vie"),
    ("印尼语", "id ind"),
    ("马来语", "ms may msa"),
    ("阿拉伯语", "ar ara"),
    ("印地语", "hi hin"),
    ("土耳其语", "tr tur"),
    ("波兰语", "pl pol"),
    ("荷兰语", "nl nld dut"),
    ("瑞典语", "sv swe"),
    ("挪威语", "no nor"),
    ("丹麦语", "da dan"),
    ("芬兰语", "fi fin"),
    ("捷克语", "cs cze ces"),
    ("匈牙利语", "hu hun"),
    ("罗马尼亚语", "ro rum ron"),
    ("乌克兰语", "uk ukr"),
    ("希腊语", "el ell gre"),
    ("希伯来语", "he heb"),
    ("波斯语", "fa per fas"),
    ("未指定", "und"),
    ("多语言", "mul"),
]


def lang_codes(entry):
    return str(entry[1]).split()


def lang_display(entry):
    codes = lang_codes(entry)
    return f"{entry[0]} ({'; '.join(codes)})"


def lang_match(code):
    code = (code or "").strip().lower()
    for entry in LANG_CHOICES:
        if code in lang_codes(entry):
            return entry
    return None


def track_type_cn(t):
    return {"video": "视频", "audio": "音频",
            "subtitle": "字幕", "subtitles": "字幕",
            "buttons": "菜单", "complex": "复合",
            "attachment": "附件"}.get((t or "").strip().lower(), "其他")


def describe_track(tr):
    kind = track_type_cn(tr.get("type"))
    codec = tr.get("codec", "?")
    props = tr.get("properties") or {}
    dim = props.get("pixel_dimensions")
    ch = props.get("audio_channels")
    hz = props.get("audio_sampling_frequency")
    extra = ""
    if dim and tr.get("type") == "video":
        extra = f" {dim}"
    elif ch:
        extra = f" {ch}ch"
        if hz:
            extra += f" {hz}Hz"
    return f"{kind} {codec}{extra}"
