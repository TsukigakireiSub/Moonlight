from __future__ import annotations

import os
import re
import shutil
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

UA = "Moonlight/1.0 (video toolbox)"

SOURCE_FFMPEG = {
    "find": lambda: _find_ffmpeg(),
    "unpack": ("7z", r"(^|/)bin/(ffmpeg|ffprobe)\.exe$"),
    "members": ("ffmpeg.exe", "ffprobe.exe"),
}

SOURCE_MKVTOOLNIX = {
    "find": lambda: _find_mkvtoolnix(),
    "unpack": ("zip", r"(^|/)(mkvmerge|mkvextract|mkvpropedit|mkvinfo)\.exe$"),
    "members": ("mkvmerge.exe", "mkvextract.exe", "mkvpropedit.exe",
                "mkvinfo.exe"),
}

SOURCE_X265 = {
    "find": lambda: _find_x265(),
    "unpack": ("7z", r"(^|/)(x265\.exe|libx265_main12\.dll)$"),
    "members": ("x265.exe", "libx265_main12.dll"),
}

SOURCE_X264 = {
    "find": lambda: _find_x264(),
    "unpack": ("plain", None),
    "members": ("x264.exe",),
}

SOURCE_MP4BOX = {
    "find": lambda: _find_mp4box(),
    "unpack": ("sfx", r"(^|/)(MP4Box\.EXE|[^/]+\.dll)$"),
    "members": (
        "MP4Box.EXE",
        "libgpac.dll", "OpenSVCDecoder.dll",
        "libcurl-x64.dll", "libsslMD.dll", "libcryptoMD.dll",
        "avcodec-60.dll", "avdevice-60.dll", "avfilter-9.dll",
        "avformat-60.dll", "avutil-58.dll",
        "postproc-57.dll", "swresample-4.dll", "swscale-7.dll",
    ),
}

SOURCES = {
    "ffmpeg": SOURCE_FFMPEG,
    "mkvtoolnix": SOURCE_MKVTOOLNIX,
    "x264": SOURCE_X264,
    "x265": SOURCE_X265,
    "MP4Box": SOURCE_MP4BOX,
}

_GROUP = {
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
    "mkvmerge": "mkvtoolnix",
    "mkvextract": "mkvtoolnix",
    "mkvpropedit": "mkvtoolnix",
    "x264": "x264",
    "x265": "x265",
    "MP4Box": "MP4Box",
}


def has_source(key):
    return _src(key) is not None


def pack(key):
    return _GROUP.get(key)


def pack_members(group):
    return [k for k, g in _GROUP.items() if g == group]


def _src(key):
    return SOURCES.get(_GROUP.get(key, key))


def _find_ffmpeg():
    text = _read("https://api.github.com/repos/GyanD/codexffmpeg/"
                 "releases?per_page=60")
    found = []
    for r in json.loads(text):
        tag = (r.get("tag_name") or "").strip()
        if not re.fullmatch(r"\d+(\.\d+)+", tag):
            continue
        for a in r.get("assets", []):
            if re.fullmatch(rf"ffmpeg-{re.escape(tag)}-full_build\.7z",
                            a.get("name", "")):
                found.append((tag, a["browser_download_url"]))
    if not found:
        raise ValueError("发布页里没有找到 full_build 包")

    def key_of(v):
        return [int(x) for x in re.findall(r"\d+", v)]

    found.sort(key=lambda it: key_of(it[0]))
    return found[-1]


def _find_mkvtoolnix():
    text = _read("https://mkvtoolnix.download/latest-release.xml")
    m = re.search(r"<version>([^<]+)</version>", text)
    if not m:
        raise ValueError("返回内容里没有版本号")
    ver = m.group(1).strip()
    return ver, (f"https://mkvtoolnix.download/windows/releases/"
                 f"{ver}/mkvtoolnix-64-bit-{ver}.zip")


def _find_x264():
    text = _read("https://artifacts.videolan.org/x264/release-win64/")
    hits = re.findall(r"x264-r(\d+)-([0-9a-f]{7})\.exe", text)
    if not hits:
        raise ValueError("目录里没有找到 x264 构建")
    rev, sha = hits[0]
    return f"0.165.{rev}", (f"https://artifacts.videolan.org/x264/"
                            f"release-win64/x264-r{rev}-{sha}.exe")


def _find_x265():
    text = _read("http://msystem.waw.pl/x265/")
    m = re.search(r"x265-([\d.]+)\+\d+-[0-9a-f]+_[a-z0-9]+-PGO\.7z", text)
    if not m:
        raise ValueError("页面里没有找到 x265 构建")
    name = m.group(0)
    return name[5:].split("_")[0], f"http://msystem.waw.pl/x265/{name}"


def _find_mp4box():
    text = _read("https://gpac.io/downloads/gpac-nightly-builds/")
    hits = re.findall(
        r"https://download\.tsi\.telecom-paristech\.fr/gpac/release/"
        r"([\d.]+)/gpac-\1-rev\d+-g[0-9a-f]+-master-x64\.exe", text)
    if not hits:
        raise ValueError("下载页里没有找到 Windows 构建")
    ver = hits[0]
    url = re.search(
        r"https://download\.tsi\.telecom-paristech\.fr/gpac/release/"
        rf"{re.escape(ver)}/gpac-[\d.]+-rev\d+-g[0-9a-f]+-master-x64\.exe",
        text).group(0)
    return f"{ver}-master", url


def _open(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def _read(url, timeout=30, tries=6):
    last = None
    for i in range(max(1, tries)):
        try:
            with _open(url, min(timeout, 20)) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            last = e
            if i + 1 < tries:
                time.sleep(0.8 * (i + 1))
    raise last


def latest(key):
    src = _src(key)
    if not src:
        return "", "", "这个工具没有自动更新源"
    try:
        ver, url = src["find"]()
    except Exception as e:
        return "", "", f"查询失败：{_brief(e)}"
    return ver, url, ""


def download(url, dst, on_progress=None, should_stop=None, timeout=60,
             tries=5):
    last = ""
    for i in range(max(1, tries)):
        ok, msg, wrote = _download_once(url, dst, on_progress, should_stop,
                                        timeout)
        if ok:
            return True, ""
        if wrote:
            return False, msg
        last = msg
        if should_stop and should_stop():
            return False, "已取消"
        if i + 1 < tries:
            time.sleep(1.2 * (i + 1))
    return False, last


def _download_once(url, dst, on_progress, should_stop, timeout):
    wrote = 0
    try:
        with _open(url, timeout) as r:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            with open(dst, "wb") as f:
                while True:
                    if should_stop and should_stop():
                        return False, "已取消", wrote
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    wrote = got
                    if on_progress:
                        on_progress(got, total)
        if total and got < total:
            return False, f"下载不完整（{got}/{total} 字节）", wrote
        return True, "", wrote
    except Exception as e:
        return False, f"下载失败：{_brief(e)}", wrote


def seven_zip():
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    for p in (base / "bin" / "7z.exe",
              base / "7z.exe",
              base / "vendor" / "7z.exe"):
        if p.is_file():
            return p
    return None


def _run_7z(archive, out_dir):
    exe = seven_zip()
    if exe is None:
        return False, "缺少 7z.exe，解不开这个格式的包"
    flags = 0x08000000 if sys.platform == "win32" else 0
    try:
        r = subprocess.run(
            [str(exe), "x", "-y", f"-o{out_dir}", str(archive)],
            capture_output=True, timeout=900, creationflags=flags)
    except Exception as e:
        return False, f"解包失败：{_brief(e)}"
    if r.returncode != 0:
        text = (r.stderr or r.stdout).decode("utf-8", "replace").strip()
        line = text.splitlines()[-1] if text else f"返回码 {r.returncode}"
        return False, f"解包失败：{line[:80]}"
    return True, ""


def _pick(root, regex, members):
    want = {n.lower(): n for n in members}
    pat = re.compile(regex, re.I) if regex else None
    best = {}
    for p in Path(root).rglob("*"):
        if not p.is_file():
            continue
        name = p.name.lower()
        if name not in want:
            continue
        rel = p.relative_to(root).as_posix()
        if pat is not None and not pat.search(rel):
            continue
        old = best.get(name)
        if old is not None and len(old[1].parts) <= len(p.parts):
            continue
        best[name] = (want[name], p)
    return list(best.values())


def _place(files, target):
    target.mkdir(parents=True, exist_ok=True)
    done = []
    olds = []
    try:
        for name, src in files:
            dest = target / name
            old = dest.with_suffix(dest.suffix + ".old")
            if dest.exists():
                try:
                    if old.exists():
                        old.unlink()
                    dest.rename(old)
                    olds.append(old)
                except OSError:
                    pass
            shutil.copyfile(src, dest)
            done.append(name)
    except Exception:
        for old in olds:
            dest = target / old.name[:-4]
            try:
                if not old.exists():
                    continue
                if dest.exists():
                    dest.unlink()
                old.rename(dest)
            except OSError:
                pass
        raise
    for old in olds:
        try:
            old.unlink()
        except OSError:
            pass
    return done


def _extract_zip(pkg, work, target, src):
    pat = re.compile(src["unpack"][1], re.I)
    want = {n.lower(): n for n in src["members"]}
    picked = []
    with zipfile.ZipFile(pkg) as z:
        for info in z.infolist():
            if info.is_dir() or not pat.search(info.filename):
                continue
            key = Path(info.filename).name.lower()
            if key not in want:
                continue
            out = Path(work) / key
            with z.open(info) as fsrc, open(out, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst)
            picked.append((want[key], out))
    return picked


def _workdir_near(target):
    parent = Path(target).resolve()
    for _ in range(4):
        if parent.is_dir():
            break
        parent = parent.parent
    try:
        return tempfile.mkdtemp(prefix=".ml_work_", dir=str(parent))
    except OSError:
        return tempfile.mkdtemp(prefix=".ml_work_")


def extract(pkg, target_dir, key):
    src = _src(key)
    if not src:
        return False, "这个工具没有自动更新源"
    mode, regex = src["unpack"]
    target = Path(target_dir)
    work = _workdir_near(target)
    try:
        if mode == "plain":
            name = src["members"][0]
            final = Path(work) / name
            shutil.move(str(pkg), str(final))
            picked = [(name, final)]
        elif mode == "zip":
            picked = _extract_zip(pkg, work, target, src)
        else:
            ok, msg = _run_7z(pkg, work)
            if not ok:
                return False, msg
            picked = _pick(work, regex, src["members"])
        if not picked:
            return False, "包里没有找到需要的文件，可能打包结构变了"
        try:
            done = _place(picked, target)
        except Exception as e:
            return False, f"写入失败：{_brief(e)}"
        return True, "、".join(done)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def update(key, target_dir, on_phase=None, on_progress=None,
           should_stop=None):
    ver, url, note = latest(key)
    if not ver:
        return False, note or "查不到最新版本"
    if not url:
        return False, note or "找不到下载地址"
    if on_phase:
        on_phase(f"正在下载 {ver}…")
    tmpdir = tempfile.mkdtemp(prefix=".ml_upd_")
    try:
        mode = _src(key)["unpack"][0]
        ext = {"zip": ".zip", "7z": ".7z", "sfx": ".exe",
               "plain": ".exe"}.get(mode, ".bin")
        pkg = os.path.join(tmpdir, "pkg" + ext)
        ok, msg = download(url, pkg, on_progress, should_stop)
        if not ok:
            return False, msg
        if on_phase:
            on_phase(f"正在解包 {ver}…")
        ok, msg = extract(pkg, target_dir, key)
        if not ok:
            return False, msg
        return True, f"已更新到 {ver}（{msg}）"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def ver_key(text):
    return tuple(int(x) for x in re.findall(r"\d+", text or ""))


def is_newer(latest, cur):
    a, b = ver_key(latest), ver_key(cur)
    if not a:
        return False
    if not b:
        return True
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b


def _brief(e):
    text = str(e) or e.__class__.__name__
    if "SSL" in text or "EOF" in text:
        return "网络被中断，可点「下载页」手动更新"
    if "timed out" in text.lower():
        return "连接超时，可点「下载页」手动更新"
    return text[:80]
