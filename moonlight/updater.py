from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

UA = "Moonlight/1.0 (video toolbox)"

SOURCES = {
    "ffmpeg": {
        "check": ("https://www.gyan.dev/ffmpeg/builds/release-version",
                  r"(\d[\w.\-]*)", 1),
        "build": lambda ver: "https://www.gyan.dev/ffmpeg/builds/"
                             "ffmpeg-release-full.zip",
        "unpack": ("zip", r"(^|/)bin/(ffmpeg|ffprobe)\.exe$"),
        "members": ("ffmpeg.exe", "ffprobe.exe"),
    },
    "mkvmerge": {
        "check": ("https://mkvtoolnix.download/latest-release.xml",
                  r"<version>([^<]+)</version>", 1),
        "build": lambda ver: (f"https://mkvtoolnix.download/windows/releases/"
                              f"{ver}/mkvtoolnix-64-bit-{ver}.zip"),
        "unpack": ("zip", r"(^|/)(mkvmerge|mkvextract|mkvpropedit|mkvinfo)\.exe$"),
        "members": ("mkvmerge.exe", "mkvextract.exe", "mkvpropedit.exe",
                    "mkvinfo.exe"),
    },
}

_GROUP = {
    "mkvmerge": "mkvmerge",
    "mkvextract": "mkvmerge",
    "mkvpropedit": "mkvmerge",
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
}


def has_source(key):
    return _GROUP.get(key) in SOURCES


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
    src = SOURCES.get(_GROUP.get(key))
    if not src:
        return "", "", "这个工具没有自动更新源"
    url, pat, grp = src["check"]
    try:
        text = _read(url)
    except Exception as e:
        return "", "", f"查询失败：{_brief(e)}"
    m = re.search(pat, text)
    if not m:
        return "", "", "查询失败：返回内容里没有版本号"
    ver = m.group(grp).strip()

    return ver, src["build"](ver), ""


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


def extract(zip_path, target_dir, key):
    src = SOURCES.get(_GROUP.get(key))
    if not src:
        return False, "这个工具没有自动更新源"
    pat = re.compile(src["unpack"][1], re.I)
    members = {n.lower(): n for n in src["members"]}
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)

    done = []
    try:
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                if info.is_dir() or not pat.search(info.filename):
                    continue
                name = Path(info.filename).name
                if name.lower() not in members:
                    continue
                dest = target / name
                old = dest.with_suffix(dest.suffix + ".old")
                if dest.exists():
                    try:
                        if old.exists():
                            old.unlink()
                        dest.rename(old)
                    except OSError:
                        pass
                with z.open(info) as fsrc, open(dest, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
                done.append(name)
    except Exception as e:
        for name in done:
            dest = target / name
            old = dest.with_suffix(dest.suffix + ".old")
            if old.exists():
                try:
                    if dest.exists():
                        dest.unlink()
                    old.rename(dest)
                except OSError:
                    pass
        return False, f"解压失败：{_brief(e)}"

    if not done:
        return False, "包里没有找到需要的程序，可能打包结构变了"
    return True, "、".join(done)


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
        zpath = os.path.join(tmpdir, "pkg.zip")
        ok, msg = download(url, zpath, on_progress, should_stop)
        if not ok:
            return False, msg
        if on_phase:
            on_phase(f"正在解包 {ver}…")
        ok, msg = extract(zpath, target_dir, key)
        if not ok:
            return False, msg
        return True, f"已更新到 {ver}（{msg}）"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _brief(e):
    text = str(e) or e.__class__.__name__
    if "SSL" in text or "EOF" in text:
        return "网络被中断，可点「下载页」手动更新"
    if "timed out" in text.lower():
        return "连接超时，可点「下载页」手动更新"
    return text[:80]
