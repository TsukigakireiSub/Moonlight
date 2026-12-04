from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from .media import probe
from .tools import explain_rc, run, signed

try:
    from PIL import Image
except ImportError:
    Image = None

VIDEO_EXTS = {".mp4", ".m4v", ".mov"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}

_TMP_STATE = {"dir": None}


def tmp_dir():
    import sys

    d = _TMP_STATE["dir"]
    if d and os.path.isdir(d):
        return d
    cands = []
    try:
        cands.append(tempfile.gettempdir())
    except Exception:
        pass
    try:
        cands.append(str(Path(sys.executable if getattr(sys, "frozen", False)
                              else __file__).resolve().parent))
    except Exception:
        pass
    try:
        cands.append(os.getcwd())
    except Exception:
        pass
    last = None
    for base in cands:
        try:
            d = tempfile.mkdtemp(prefix="ml_cover_", dir=base)
            _TMP_STATE["dir"] = d
            return d
        except Exception as e:
            last = e
    raise RuntimeError(f"无法创建临时目录：{last}")


def writable_dir(path):
    try:
        d = Path(path)
        if not d.is_dir():
            return False
        t = d / f".__ml_wc_{os.getpid()}.tmp"
        with open(t, "wb") as f:
            f.write(b"1")
        t.unlink()
        return True
    except Exception:
        return False


def _desktop_dirs():
    home = Path.home()
    return [home / "Desktop", home / "OneDrive" / "Desktop",
            home / "Documents", home]


def resolve_out_path(output_path, video_path=""):
    out = Path(output_path)
    if writable_dir(out.parent):
        return str(out), ""

    for d in _desktop_dirs():
        if writable_dir(d):
            alt = d / out.name
            n = 2
            while alt.exists():
                alt = d / f"{out.stem}_{n}{out.suffix}"
                n += 1
            return str(alt), f"原目录无法写入，已改存到 {d}"

    if video_path and writable_dir(Path(video_path).parent):
        d = Path(video_path).parent
        alt = d / out.name
        n = 2
        while alt.exists():
            alt = d / f"{out.stem}_{n}{out.suffix}"
            n += 1
        return str(alt), f"原目录无法写入，已改存到 {d}"

    return str(out), ""


def _writable_alt(output_path, video_path=""):
    for d in _desktop_dirs():
        if writable_dir(d):
            return str(d)
    if video_path and writable_dir(Path(video_path).parent):
        return str(Path(video_path).parent)
    return ""


def prepare_cover(src, out_dir=None):
    out_dir = out_dir or tmp_dir()
    dst = os.path.join(out_dir, "cover_%d.png" % (abs(hash(str(src))) % 10_000_000))
    if Image is None:
        shutil.copyfile(src, dst)
        return dst
    im = Image.open(src)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    im.thumbnail((1280, 1280), Image.LANCZOS)
    im.save(dst, "PNG", optimize=True)
    return dst


def make_output_path(video_path, out_dir=None, suffix="_封面", ext=".mp4"):
    p = Path(video_path)
    d = Path(out_dir) if out_dir else p.parent
    cand = d / f"{p.stem}{suffix}{ext}"
    n = 2
    while cand.exists():
        cand = d / f"{p.stem}{suffix}_{n}{ext}"
        n += 1
    return cand


def embed_cover(ffmpeg, ffprobe, video_path, cover_image, output_path, progress=None):
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not os.path.isfile(video_path):
        return False, "视频文件不存在"
    if not os.path.isfile(cover_image):
        return False, "封面图片不存在"

    try:
        info = probe(ffprobe, video_path)
    except Exception as e:
        return False, str(e)
    if not info:
        return False, "无法读取视频信息，文件可能损坏"
    if not info["has_video"]:
        return False, "这个文件里没有视频流，无法添加封面"

    if progress:
        progress("正在整理封面图片…")
    cover_ready = prepare_cover(cover_image)

    output_path, moved = resolve_out_path(output_path, video_path)
    if moved and progress:
        progress(moved)

    vstreams = [s for s in info["streams"] if s.get("codec_type") == "video"]
    old_covers = info["cover_indexes"]
    normal_v = len(vstreams) - len(old_covers)

    cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video_path),
           "-i", cover_ready, "-map", "0"]
    for idx in old_covers:
        cmd += ["-map", f"-0:{idx}"]
    cmd += ["-map", "1", "-c", "copy",
            f"-disposition:v:{normal_v}", "attached_pic",
            "-map_metadata", "0", "-map_chapters", "0", str(output_path)]

    if progress:
        progress("正在封装…")
    rc, _, err = run(cmd, timeout=1800)

    if rc != 0 and signed(rc) == -13:
        alt_dir = _writable_alt(output_path, video_path)
        if alt_dir:
            alt = Path(alt_dir) / Path(output_path).name
            n = 2
            while alt.exists():
                alt = Path(alt_dir) / f"{Path(output_path).stem}_{n}{Path(output_path).suffix}"
                n += 1
            if progress:
                progress(f"原目录写入被拒绝，正在改存到 {alt_dir} 重试…")
            rc2, _, err2 = run(cmd[:-1] + [str(alt)], timeout=1800)
            if rc2 == 0:
                return True, str(alt)
            rc, err = rc2, err2

    if rc != 0:
        return False, f"封装失败：{explain_rc(rc, err)}"

    try:
        if probe(ffprobe, str(output_path))["cover_count"] < 1:
            return False, "封装完成但未检测到封面，请检查源文件格式"
    except Exception:
        pass
    return True, str(output_path)


def remove_cover(ffmpeg, ffprobe, video_path, output_path, progress=None):
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not os.path.isfile(video_path):
        return False, "视频文件不存在"

    info = probe(ffprobe, video_path)
    if not info:
        return False, "无法读取视频信息，文件可能损坏"
    if not info["has_video"]:
        return False, "这个文件里没有视频流"
    if not info["cover_count"]:
        return False, "这个视频本来就没有封面"

    if progress:
        progress("正在移除封面…")
    cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video_path), "-map", "0"]
    for idx in info["cover_indexes"]:
        cmd += ["-map", f"-0:{idx}"]
    cmd += ["-c", "copy", "-map_metadata", "0", "-map_chapters", "0", str(output_path)]

    rc, _, err = run(cmd, timeout=1800)

    if rc != 0 and signed(rc) == -13:
        alt_dir = _writable_alt(output_path, video_path)
        if alt_dir:
            alt = Path(alt_dir) / Path(output_path).name
            n = 2
            while alt.exists():
                alt = Path(alt_dir) / f"{Path(output_path).stem}_{n}{Path(output_path).suffix}"
                n += 1
            if progress:
                progress(f"原目录写入被拒绝，正在改存到 {alt_dir} 重试…")
            rc2, _, err2 = run(cmd[:-1] + [str(alt)], timeout=1800)
            if rc2 == 0:
                return True, str(alt)
            rc, err = rc2, err2

    if rc != 0:
        return False, f"移除失败：{explain_rc(rc, err)}"

    try:
        if probe(ffprobe, str(output_path))["cover_count"]:
            return False, "移除后仍检测到封面，请检查源文件格式"
    except Exception:
        pass
    return True, str(output_path)


def extract_cover(ffmpeg, ffprobe, video_path, out_path_without_ext, progress=None):
    if not ffmpeg:
        return False, "找不到 ffmpeg，请到「设置」里指定路径"
    if not os.path.isfile(video_path):
        return False, "视频文件不存在"

    info = probe(ffprobe, video_path)
    if not info:
        return False, "无法读取视频信息，文件可能损坏"
    if not info["cover_count"]:
        return False, "这个视频没有内嵌封面，无法提取"

    cand = Path(str(out_path_without_ext) + ".png")
    n = 2
    while cand.exists():
        cand = Path(f"{out_path_without_ext}_{n}.png")
        n += 1

    if progress:
        progress("正在提取封面…")
    idx = info["cover_indexes"][0]
    cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video_path),
           "-map", f"0:{idx}", "-frames:v", "1", "-c:v", "png", str(cand)]

    rc, _, err = run(cmd, timeout=300)

    if (rc != 0 or not cand.exists()) and signed(rc) == -13:
        alt_dir = _writable_alt(str(cand), video_path)
        if alt_dir:
            alt = Path(alt_dir) / cand.name
            n = 2
            while alt.exists():
                alt = Path(alt_dir) / f"{cand.stem}_{n}.png"
                n += 1
            if progress:
                progress(f"原目录写入被拒绝，正在改存到 {alt_dir} 重试…")
            rc2, _, err2 = run(cmd[:-1] + [str(alt)], timeout=300)
            if rc2 == 0 and alt.exists() and alt.stat().st_size > 0:
                return True, str(alt)
            rc, err, cand = rc2, err2, alt

    if rc != 0 or not cand.exists() or cand.stat().st_size == 0:
        return False, f"提取失败：{explain_rc(rc, err)}"
    return True, str(cand)


def pair_lists(videos, images, single=False):
    videos = list(videos)
    images = list(images)
    nv, ni = len(videos), len(images)
    if single:
        pairs = [(v, images[0]) for v in videos] if images else []
        return pairs, False, nv, ni
    n = min(nv, ni)
    pairs = [(videos[i], images[i]) for i in range(n)]
    mismatch = bool(videos or images) and nv != ni
    return pairs, mismatch, nv, ni


def batch_embed(ffmpeg, ffprobe, pairs, out_dir=None, progress=None, should_stop=None):
    total = len(pairs)
    ok_count = 0
    failures = []
    for i, (video, image) in enumerate(pairs, 1):
        if should_stop and should_stop():
            break
        name = Path(video).name
        if progress:
            progress(i, total, name, None)

        out = make_output_path(video, out_dir)
        try:
            ok, msg = embed_cover(ffmpeg, ffprobe, video, image, str(out))
        except Exception as e:
            ok, msg = False, str(e)
        if ok:
            ok_count += 1
        else:
            failures.append((name, msg))

        if progress:
            progress(i, total, name, bool(ok))
    return ok_count, failures


def batch_op(ffmpeg, ffprobe, videos, action, out_dir=None,
             progress=None, should_stop=None):
    total = len(videos)
    ok_count = 0
    failures = []
    outputs = []
    for i, video in enumerate(videos, 1):
        if should_stop and should_stop():
            break
        name = Path(video).name
        if progress:
            progress(i, total, name, None)

        base = Path(out_dir) if out_dir else Path(video).parent
        if action == "remove":
            out = base / f"{Path(video).stem}_无封面{Path(video).suffix}"
            n = 2
            while out.exists():
                out = base / f"{Path(video).stem}_无封面_{n}{Path(video).suffix}"
                n += 1
            ok, msg = remove_cover(ffmpeg, ffprobe, video, str(out))
        else:
            out = base / f"{Path(video).stem}_封面图"
            n = 2
            while Path(str(out) + ".png").exists():
                out = base / f"{Path(video).stem}_封面图_{n}"
                n += 1
            ok, msg = extract_cover(ffmpeg, ffprobe, video, str(out))

        if ok:
            ok_count += 1
            outputs.append(msg)
        else:
            failures.append((name, msg))

        if progress:
            progress(i, total, name, bool(ok))
    return ok_count, failures, outputs


def natural_key(text):
    import re as _re

    return [int(t) if t.isdigit() else t.lower()
            for t in _re.split(r"(\d+)", str(text))]


def scan_folder(folder, exts):
    out = []
    try:
        for p in Path(folder).iterdir():
            if p.is_file() and p.suffix.lower() in exts:
                out.append(p)
    except Exception:
        return []
    return sorted(out, key=lambda x: natural_key(x.name))


def collect_files(paths, exts):
    got = []
    seen = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            items = scan_folder(p, exts)
        elif p.is_file() and p.suffix.lower() in exts:
            items = [p]
        else:
            continue
        for it in items:
            try:
                key = str(it.resolve()).lower()
            except Exception:
                key = str(it).lower()
            if key in seen:
                continue
            seen.add(key)
            got.append(it)
    return sorted(got, key=lambda x: natural_key(x.name))
