from __future__ import annotations

import os
from pathlib import Path

from .media import audio_streams, identify, probe, subtitle_streams, video_streams
from .tools import explain_rc, human_size, run

FONT_EXTS = {".ttf", ".otf", ".ttc", ".woff", ".woff2", ".pfb", ".pfm"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"}

AUDIO_CONTAINER = {
    "aac": ".m4a",
    "alac": ".m4a",
    "mp3": ".mp3",
    "flac": ".flac",
    "opus": ".opus",
    "vorbis": ".ogg",
    "ac3": ".ac3",
    "eac3": ".eac3",
    "dts": ".dts",
    "truehd": ".thd",
    "pcm_s16le": ".wav",
    "pcm_s24le": ".wav",
}

SUB_CONTAINER = {
    "ass": ".ass",
    "ssa": ".ssa",
    "subrip": ".srt",
    "srt": ".srt",
    "webvtt": ".vtt",
    "hdmv_pgs_subtitle": ".sup",
    "dvd_subtitle": ".sub",
    "mov_text": ".srt",
}

VIDEO_CONTAINER = {
    "h264": ".h264",
    "hevc": ".h265",
    "mpeg4": ".m4v",
    "vp9": ".ivf",
    "av1": ".ivf",
}


def _unique(path):
    p = Path(path)
    if not p.exists():
        return p
    n = 2
    while True:
        cand = p.with_name(f"{p.stem}_{n}{p.suffix}")
        if not cand.exists():
            return cand
        n += 1


def _guess_ext(stream, kind):
    codec = (stream or {}).get("codec_name", "")
    table = {"audio": AUDIO_CONTAINER, "subtitle": SUB_CONTAINER,
             "video": VIDEO_CONTAINER}.get(kind, {})
    return table.get(codec, "")


def extract_track(ffmpeg, ffprobe, media_path, stream_index, kind,
                  out_dir="", out_name="", progress=None):
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not os.path.isfile(media_path):
        return False, "文件不存在"

    info = probe(ffprobe, media_path)
    if not info:
        return False, "无法读取文件信息，可能已损坏"
    streams = info.get("streams") or []
    if not (0 <= stream_index < len(streams)):
        return False, "轨道序号超出范围"
    st = streams[stream_index]
    if st.get("codec_type") != kind:
        return False, f"轨道 {stream_index} 不是{kind}类型"

    base = Path(out_dir) if out_dir else Path(media_path).parent
    try:
        base.mkdir(parents=True, exist_ok=True)
    except Exception:
        return False, f"无法创建输出目录：{base}"

    if out_name:
        stem = out_name
    else:
        stem = Path(media_path).stem

    ext = _guess_ext(st, kind)
    if not ext:
        ext = {"audio": ".mka", "subtitle": ".srt", "video": ".mkv"}[kind]

    target = _unique(base / f"{stem}{ext}")

    cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(media_path),
           "-map", f"0:{stream_index}"]
    if kind == "video":
        cmd += ["-c", "copy"]
    elif kind == "audio":
        cmd += ["-c:a", "copy"]
        if ext == ".m4a":
            cmd += ["-c", "copy"]
    else:
        if ext in (".srt", ".ass", ".vtt"):
            cmd += ["-c:s", "srt" if ext == ".srt" else
                    ("ass" if ext == ".ass" else "webvtt")]
        else:
            cmd += ["-c:s", "copy"]

    cmd += [str(target)]

    if progress:
        progress(None, "正在抽取…")
    rc, _, err = run(cmd, timeout=3600)
    if rc != 0:
        if kind == "subtitle" and ext in (".srt", ".ass", ".vtt"):
            sup = _unique(base / f"{stem}.sup")
            cmd2 = [ffmpeg, "-hide_banner", "-y", "-i", str(media_path),
                    "-map", f"0:{stream_index}", "-c:s", "copy", str(sup)]
            rc2, _, err2 = run(cmd2, timeout=3600)
            if rc2 == 0 and sup.exists() and sup.stat().st_size > 0:
                if progress:
                    progress(100, "抽取完成")
                return True, str(sup)
            return False, f"抽取失败：{explain_rc(rc, err)}"
        return False, f"抽取失败：{explain_rc(rc, err)}"

    if not target.exists() or target.stat().st_size == 0:
        return False, "抽取结束但没有生成有效文件"
    if progress:
        progress(100, "抽取完成")
    return True, str(target)


def _hms(seconds):
    try:
        sec = max(0.0, float(seconds))
    except (TypeError, ValueError):
        sec = 0.0
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def list_chapters(ffprobe, media_path):
    info = probe(ffprobe, media_path)
    out = []
    for i, ch in enumerate(info.get("chapters") or [], 1):
        tags = ch.get("tags") or {}
        title = tags.get("title") or f"第 {i} 章"
        out.append({
            "title": title,
            "start_text": _hms(ch.get("start_time")),
            "end_text": _hms(ch.get("end_time")),
            "start": ch.get("start_time"),
            "end": ch.get("end_time"),
        })
    return out


def extract_chapters(ffprobe, media_path, out_dir="", out_name=""):
    if not os.path.isfile(media_path):
        return False, "文件不存在"
    chs = list_chapters(ffprobe, media_path)
    if not chs:
        return False, "这个文件没有章节"

    base = Path(out_dir) if out_dir else Path(media_path).parent
    try:
        base.mkdir(parents=True, exist_ok=True)
    except Exception:
        return False, f"无法创建输出目录：{base}"
    stem = out_name or Path(media_path).stem
    target = _unique(base / f"{stem}_章节.xml")

    def _ns(seconds):
        try:
            sec = max(0.0, float(seconds))
        except (TypeError, ValueError):
            sec = 0.0
        h = int(sec // 3600)
        m = int(sec % 3600 // 60)
        return f"{h:02d}:{m:02d}:{sec % 60:012.9f}"

    def _esc(text):
        return (str(text).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!DOCTYPE Chapters SYSTEM "matroskachapters.dtd">',
             "<Chapters>", "  <EditionEntry>"]
    for ch in chs:
        lines.append("    <ChapterAtom>")
        lines.append(f"      <ChapterTimeStart>{_ns(ch['start'])}</ChapterTimeStart>")
        if ch.get("end"):
            lines.append(f"      <ChapterTimeEnd>{_ns(ch['end'])}</ChapterTimeEnd>")
        lines.append("      <ChapterDisplay>")
        lines.append(f"        <ChapterString>{_esc(ch['title'])}</ChapterString>")
        lines.append("        <ChapterLanguage>und</ChapterLanguage>")
        lines.append("      </ChapterDisplay>")
        lines.append("    </ChapterAtom>")
    lines += ["  </EditionEntry>", "</Chapters>"]
    try:
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception as e:
        return False, f"写入章节文件失败：{e}"
    return True, str(target)


def list_attachments(mkvmerge, media_path):
    if not mkvmerge or not os.path.isfile(media_path):
        return []
    data = identify(mkvmerge, media_path)
    out = []
    for att in data.get("attachments") or []:
        name = att.get("file_name") or f"附件{att.get('id', '')}"
        mime = att.get("content_type") or ""
        size = att.get("size") or 0
        out.append({
            "id": att.get("id"),
            "name": name,
            "mime": mime,
            "size": size,
            "size_text": human_size(size) if size else "",
            "kind": _attach_kind(name, mime),
        })
    return out


def _attach_kind(name, mime):
    m = (mime or "").lower()
    ext = Path(name).suffix.lower()
    if "font" in m or ext in FONT_EXTS:
        return "font"
    if m.startswith("image/") or ext in IMAGE_EXTS:
        return "image"
    return "other"


def extract_attachments(mkvextract, mkvmerge, media_path, ids=None, out_dir="",
                        progress=None):
    if not mkvextract:
        return 0, [(Path(media_path).name, "找不到 mkvextract，无法抽取附件")], []
    if not os.path.isfile(media_path):
        return 0, [(Path(media_path).name, "文件不存在")], []

    atts = list_attachments(mkvmerge, media_path)
    if not atts:
        return 0, [(Path(media_path).name, "这个文件里没有附件")], []
    if ids:
        want = set(ids)
        atts = [a for a in atts if a["id"] in want]
        if not atts:
            return 0, [(Path(media_path).name, "没有勾选任何附件")], []

    base = Path(out_dir) if out_dir else Path(media_path).parent
    try:
        base.mkdir(parents=True, exist_ok=True)
    except Exception:
        return 0, [(Path(media_path).name, f"无法创建输出目录：{base}")], []

    targets, used = [], set()
    for att in atts:
        target = _unique_in(base, _safe_name(att["name"]), used)
        used.add(target.name.lower())
        targets.append(target)

    if progress:
        progress(None, f"正在抽取 {len(atts)} 个附件…")
    spec = [f"{a['id']}:{str(t)}" for a, t in zip(atts, targets)]
    rc, _out, err = run([mkvextract, str(media_path), "attachments"] + spec,
                        timeout=1800)

    ok_count, fails, outs = 0, [], []
    for att, target in zip(atts, targets):
        if target.is_file():
            ok_count += 1
            outs.append(str(target))
        else:
            fails.append((att["name"], explain_rc(rc, err)))
    if progress:
        progress(100, "附件抽取完成")
    return ok_count, fails, outs


def _safe_name(name):
    text = str(name).replace("\\", "_").replace("/", "_")
    for ch in '<>:"|?*':
        text = text.replace(ch, "_")
    text = text.strip().strip(".")
    return text or "attachment"


def _unique_in(base, name, taken):
    cand = base / name
    if not cand.exists() and name.lower() not in taken:
        return cand
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while True:
        alt = f"{stem}_{n}{suffix}"
        cand = base / alt
        if not cand.exists() and alt.lower() not in taken:
            return cand
        n += 1


def list_tracks(ffprobe, media_path):
    info = probe(ffprobe, media_path)
    out = []
    for st in info.get("streams") or []:
        kind = st.get("codec_type")
        if kind not in ("video", "audio", "subtitle"):
            continue
        if kind == "video" and (st.get("disposition") or {}).get("attached_pic"):
            continue
        tags = st.get("tags") or {}
        out.append({
            "index": st.get("index"),
            "kind": kind,
            "codec": st.get("codec_name", "?"),
            "lang": tags.get("language", "") or "",
            "title": tags.get("title", "") or "",
            "channels": st.get("channels"),
            "width": st.get("width"),
            "height": st.get("height"),
            "ext": _guess_ext(st, kind) or "",
        })
    return out


def extract_all_audio(ffmpeg, ffprobe, media_path, out_dir="", progress=None):
    info = probe(ffprobe, media_path)
    if not info:
        return 0, [(Path(media_path).name, "无法读取文件信息")], []
    auds = audio_streams(info)
    if not auds:
        return 0, [(Path(media_path).name, "这个文件里没有音频轨")], []

    ok_count, fails, outs = 0, [], []
    for i, st in enumerate(auds, 1):
        if progress:
            progress(None, f"正在抽取第 {i}/{len(auds)} 条音频…")
        suffix = f"_音轨{i}" if len(auds) > 1 else "_音频"
        ok, msg = extract_track(
            ffmpeg, ffprobe, media_path, st["index"], "audio",
            out_dir=out_dir, out_name=Path(media_path).stem + suffix,
        )
        if ok:
            ok_count += 1
            outs.append(msg)
        else:
            fails.append((Path(media_path).name, msg))
    return ok_count, fails, outs


def extract_all_subtitles(ffmpeg, ffprobe, media_path, out_dir="", progress=None):
    info = probe(ffprobe, media_path)
    if not info:
        return 0, [(Path(media_path).name, "无法读取文件信息")], []
    subs = subtitle_streams(info)
    if not subs:
        return 0, [(Path(media_path).name, "这个文件里没有字幕轨")], []

    ok_count, fails, outs = 0, [], []
    for i, st in enumerate(subs, 1):
        if progress:
            progress(None, f"正在抽取第 {i}/{len(subs)} 条字幕…")
        lang = (st.get("tags") or {}).get("language", "")
        suffix = f"_{lang}" if lang and lang != "und" else f"_字幕{i}"
        ok, msg = extract_track(
            ffmpeg, ffprobe, media_path, st["index"], "subtitle",
            out_dir=out_dir, out_name=Path(media_path).stem + suffix,
        )
        if ok:
            ok_count += 1
            outs.append(msg)
        else:
            fails.append((Path(media_path).name, msg))
    return ok_count, fails, outs
