from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FIELDS = ("encoder", "codec", "crf", "preset", "depth", "extra")

_BAD_CHARS = re.compile(r'[\\/:*?"<>|]+')


def preset_dir():
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    d = base / "preset"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path.home() / "Moonlight" / "preset"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    return d


def safe_name(name):
    text = _BAD_CHARS.sub("_", str(name or "").strip())
    return text.strip(" .") or "未命名"


def load_all():
    out = []
    d = preset_dir()
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        item = {"name": f.stem}
        for k in FIELDS:
            if k in data:
                item[k] = data[k]
        out.append(item)
    return out


def save(name, state):
    item = {}
    for k in FIELDS:
        if k in state:
            item[k] = state[k]
    item["name"] = str(name)
    d = preset_dir()
    try:
        (d / f"{safe_name(name)}.json").write_text(
            json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, str(d)
    except Exception as e:
        return False, str(e)


def remove(name):
    f = preset_dir() / f"{safe_name(name)}.json"
    try:
        if f.is_file():
            f.unlink()
            return True
    except Exception:
        pass
    return False


def exists(name):
    return (preset_dir() / f"{safe_name(name)}.json").is_file()
