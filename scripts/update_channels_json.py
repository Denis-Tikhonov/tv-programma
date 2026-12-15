#!/usr/bin/env python3
"""Update epg/channels.json from XMLTV sources + optional filter file.
New channels → enabled=true. Existing enabled preserved.
Filter tvg-ids force-enable listed ids (and create stubs if needed).
"""
from __future__ import annotations

import gzip
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path


def extract_channels(path: Path, source_tag: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    if not path.exists():
        print(f"Skip missing: {path}", file=sys.stderr)
        return found
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as f:
        for event, elem in ET.iterparse(f, events=("end",)):
            if elem.tag != "channel":
                elem.clear()
                continue
            cid = elem.get("id")
            if not cid:
                elem.clear()
                continue
            names = [n.text.strip() for n in elem.findall("display-name") if n.text and n.text.strip()]
            icon = None
            ic = elem.find("icon")
            if ic is not None:
                icon = ic.get("src")
            found[cid] = {
                "id": cid,
                "names": names or [cid],
                "icon": icon,
                "sources": [source_tag],
            }
            elem.clear()
    print(f"  {source_tag}: {len(found)} channels from {path.name}")
    return found


def parse_filter_ids(path: Path) -> dict[str, str]:
    """tvg-id -> name from filter file (only rows with id)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("###") or "|" not in line:
            continue
        name, tid = line.split("|", 1)
        name, tid = name.strip(), tid.strip()
        if tid:
            out[tid] = name or tid
    return out


def load_registry(path: Path) -> dict:
    if path.exists():
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if "channels" not in data:
            data = {"version": 1, "channels": data if isinstance(data, list) else []}
        return data
    return {"version": 1, "updated_at": None, "channels": []}


def save_registry(path: Path, data: dict) -> None:
    data["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    args = [a for a in sys.argv[1:] if a != "--strict-filter"]
    root = Path(args[0] if args else ".")
    reg_path = root / "epg" / "channels.json"
    filter_path = root / "epg" / "channels-filter.txt"

    sources = [
        (root / "epg" / "1lot.xml.gz", "1lot"),
        (root / "epg" / "epgone.xml.gz", "epgone"),
        (root / "epg" / "stream4k.xml.gz", "stream4k"),
    ]

    print("Updating channels.json ...")
    extracted: dict[str, dict] = {}
    for path, tag in sources:
        part = extract_channels(path, tag)
        for cid, info in part.items():
            if cid in extracted:
                for n in info["names"]:
                    if n not in extracted[cid]["names"]:
                        extracted[cid]["names"].append(n)
                for s in info["sources"]:
                    if s not in extracted[cid]["sources"]:
                        extracted[cid]["sources"].append(s)
                if info.get("icon") and not extracted[cid].get("icon"):
                    extracted[cid]["icon"] = info["icon"]
            else:
                extracted[cid] = info

    reg = load_registry(reg_path)
    by_id = {c["id"]: c for c in reg.get("channels", []) if c.get("id")}
    new_n = upd_n = 0

    for cid, info in extracted.items():
        if cid in by_id:
            old = by_id[cid]
            names = list(old.get("names") or [])
            for n in info.get("names") or []:
                if n and n not in names:
                    names.append(n)
            old["names"] = names
            srcs = list(old.get("sources") or [])
            for s in info.get("sources") or []:
                if s not in srcs:
                    srcs.append(s)
            old["sources"] = srcs
            if info.get("icon") and not old.get("icon"):
                old["icon"] = info["icon"]
            if "enabled" not in old:
                old["enabled"] = True
            upd_n += 1
        else:
            by_id[cid] = {
                "id": cid,
                "names": info.get("names") or [cid],
                "icon": info.get("icon"),
                "sources": list(info.get("sources") or []),
                "enabled": True,
            }
            new_n += 1

    # Filter: ensure listed tvg-ids exist; mark enabled true for filter ids present in EPG
    # Optionally disable channels not in filter if filter is non-empty (strict mode via env-like flag)
    filter_ids = parse_filter_ids(filter_path)
    strict = "--strict-filter" in sys.argv
    if filter_ids:
        print(f"Filter ids: {len(filter_ids)}")
        for tid, name in filter_ids.items():
            if tid in by_id:
                by_id[tid]["enabled"] = True
                names = list(by_id[tid].get("names") or [])
                if name and name not in names:
                    names.insert(0, name)
                    by_id[tid]["names"] = names
            # do not create stub channels without EPG data
        if strict:
            keep = set(filter_ids.keys())
            for cid, ch in by_id.items():
                if cid not in keep:
                    ch["enabled"] = False
            print("Strict filter: disabled channels not in filter file")

    def sort_key(c):
        names = c.get("names") or [c["id"]]
        return ((names[0] or c["id"]).lower(), c["id"])

    on = sorted((c for c in by_id.values() if c.get("enabled", True)), key=sort_key)
    off = sorted((c for c in by_id.values() if not c.get("enabled", True)), key=sort_key)
    reg["channels"] = on + off
    reg["version"] = reg.get("version") or 1
    save_registry(reg_path, reg)

    en = sum(1 for c in reg["channels"] if c.get("enabled", True))
    print(f"Registry: new={new_n} updated={upd_n} total={len(reg['channels'])} enabled={en}")
    print(f"Wrote {reg_path}")


if __name__ == "__main__":
    main()
