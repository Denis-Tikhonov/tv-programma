#!/usr/bin/env python3
"""Update epg/channels.json from XMLTV .gz sources. New channels → enabled=true."""
from __future__ import annotations

import gzip
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path


def extract_channels(path: Path, source_tag: str) -> dict[str, dict]:
    """channel id -> {id, names, icon, sources}"""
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


def merge_from_sources(registry: dict, extracted: dict[str, dict]) -> tuple[int, int]:
    """Returns (new_count, updated_count). Preserves enabled for existing ids."""
    by_id = {c["id"]: c for c in registry.get("channels", []) if c.get("id")}
    new_n = upd_n = 0
    for cid, info in extracted.items():
        if cid in by_id:
            old = by_id[cid]
            # merge names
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
            # enabled preserved
            if "enabled" not in old:
                old["enabled"] = True
            upd_n += 1
        else:
            by_id[cid] = {
                "id": cid,
                "names": info.get("names") or [cid],
                "icon": info.get("icon"),
                "sources": list(info.get("sources") or []),
                "enabled": True,  # new channels default ON
            }
            new_n += 1
    # ON first, then OFF; within block by name
    def sort_key(c):
        names = c.get("names") or [c["id"]]
        return ((names[0] or c["id"]).lower(), c["id"])

    on = sorted((c for c in by_id.values() if c.get("enabled", True)), key=sort_key)
    off = sorted((c for c in by_id.values() if not c.get("enabled", True)), key=sort_key)
    registry["channels"] = on + off
    registry["version"] = registry.get("version") or 1
    return new_n, upd_n


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    reg_path = root / "epg" / "channels.json"
    lot = root / "epg" / "1lot.xml.gz"
    gab = root / "epg" / "gabbarit.xml.gz"

    print("Updating channels.json ...")
    extracted: dict[str, dict] = {}
    for path, tag in ((lot, "1lot"), (gab, "gabbarit")):
        part = extract_channels(path, tag)
        for cid, info in part.items():
            if cid in extracted:
                # merge sources/names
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
    before = len(reg.get("channels") or [])
    new_n, upd_n = merge_from_sources(reg, extracted)
    save_registry(reg_path, reg)
    on = sum(1 for c in reg["channels"] if c.get("enabled", True))
    off = len(reg["channels"]) - on
    print(f"Registry: was {before}, now {len(reg['channels'])} (new={new_n}, touched={upd_n})")
    print(f"  enabled={on} disabled={off}")
    print(f"Wrote {reg_path}")


if __name__ == "__main__":
    main()
