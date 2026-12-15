#!/usr/bin/env python3
"""Merge multiple XMLTV .gz (priority order). Filter by channels.json and/or filter file."""
from __future__ import annotations

import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_GZ_BYTES = 35 * 1024 * 1024


def parse_xmltv_time(s: str) -> datetime | None:
    if not s or len(s) < 14:
        return None
    try:
        return datetime(
            int(s[0:4]), int(s[4:6]), int(s[6:8]),
            int(s[8:10]), int(s[10:12]), int(s[12:14]),
            tzinfo=timezone.utc,
        )
    except Exception:
        return None


def day_range(days: int) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    if days <= 1:
        return start, start + timedelta(days=1)
    if days <= 3:
        return start - timedelta(days=1), start + timedelta(days=2)
    return start - timedelta(days=2), start + timedelta(days=5)


def norm_name(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\b(hd|fhd|uhd|4k|orig)\b", "", s)
    s = re.sub(r"[^\wа-яёa-z0-9]+", "", s, flags=re.IGNORECASE)
    return s


def parse_filter_file(path: Path) -> tuple[set[str], set[str]]:
    """Returns (tvg_ids, names_without_id)."""
    ids: set[str] = set()
    names: set[str] = set()
    if not path.exists():
        return ids, names
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("###"):
            continue
        if "|" not in line:
            continue
        name, tid = line.split("|", 1)
        name, tid = name.strip(), tid.strip()
        if tid:
            ids.add(tid)
        elif name:
            names.add(name)
    return ids, names


def load_enabled_ids(registry_path: Path) -> set[str] | None:
    if not registry_path.exists():
        return None
    with open(registry_path, encoding="utf-8") as f:
        data = json.load(f)
    channels = data.get("channels") or []
    if not channels:
        return None
    enabled = {c["id"] for c in channels if c.get("id") and c.get("enabled", True)}
    disabled = sum(1 for c in channels if c.get("id") and not c.get("enabled", True))
    print(f"Registry {registry_path}: enabled={len(enabled)} disabled={disabled}")
    return enabled


def extract_all_channels(path: Path) -> dict[str, dict]:
    """id -> {id, names, icon} (no programme filter)."""
    channels: dict[str, dict] = {}
    if not path.exists():
        return channels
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
            channels[cid] = {"id": cid, "names": names or [cid], "icon": icon}
            elem.clear()
    return channels


def resolve_allow_ids(
    filter_path: Path | None,
    registry_path: Path | None,
    source_paths: list[Path],
) -> set[str] | None:
    """
    Priority of allow-list:
    1) channels.json enabled ids if non-empty registry
    2) else filter file: tvg-ids + name matches against sources
    3) else None (all)
    """
    reg = load_enabled_ids(registry_path) if registry_path else None
    if reg is not None:
        return reg

    if not filter_path or not filter_path.exists():
        print("No registry/filter — merge ALL channels")
        return None

    f_ids, f_names = parse_filter_file(filter_path)
    print(f"Filter file: {len(f_ids)} ids, {len(f_names)} name-only rows")

    allow = set(f_ids)
    if f_names:
        name_map: dict[str, list[str]] = {}
        for sp in source_paths:
            for cid, ch in extract_all_channels(sp).items():
                for n in ch.get("names") or []:
                    nn = norm_name(n)
                    if nn:
                        name_map.setdefault(nn, []).append(cid)
        matched = 0
        for name in f_names:
            nn = norm_name(name)
            for cid in name_map.get(nn, []):
                allow.add(cid)
                matched += 1
        print(f"Name matches → {matched} channel id links")

    print(f"Allow list size: {len(allow)}")
    return allow if allow else None


def load_filtered(
    path: Path,
    range_start: datetime,
    range_end: datetime,
    only_channel_ids: set[str] | None,
    skip_channel_ids: set[str] | None = None,
) -> tuple[dict[str, dict], list[dict]]:
    channels: dict[str, dict] = {}
    programmes: list[dict] = []
    skip = skip_channel_ids or set()
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as f:
        for event, elem in ET.iterparse(f, events=("end",)):
            tag = elem.tag
            if tag == "channel":
                cid = elem.get("id")
                if not cid or cid in skip:
                    elem.clear()
                    continue
                if only_channel_ids is not None and cid not in only_channel_ids:
                    elem.clear()
                    continue
                names = [n.text or "" for n in elem.findall("display-name")]
                icon = None
                ic = elem.find("icon")
                if ic is not None:
                    icon = ic.get("src")
                channels[cid] = {"id": cid, "names": names, "icon": icon}
                elem.clear()
            elif tag == "programme":
                cid = elem.get("channel")
                start_s = elem.get("start")
                if not cid or not start_s or cid in skip:
                    elem.clear()
                    continue
                if only_channel_ids is not None and cid not in only_channel_ids:
                    elem.clear()
                    continue
                st = parse_xmltv_time(start_s)
                if st is None or st < range_start or st >= range_end:
                    elem.clear()
                    continue
                stop_s = elem.get("stop")
                title_el = elem.find("title")
                desc_el = elem.find("desc")
                cat_el = elem.find("category")
                programmes.append({
                    "channel": cid,
                    "start": start_s,
                    "stop": stop_s,
                    "title": title_el.text if title_el is not None else "",
                    "desc": desc_el.text if desc_el is not None else "",
                    "category": cat_el.text if cat_el is not None else "",
                })
                elem.clear()
            else:
                elem.clear()
    return channels, programmes


def write_xmltv(path_gz: Path, channels: dict, programmes: list) -> None:
    root = ET.Element("tv", generator_info_name="tv-programma-merge")
    for cid, ch in channels.items():
        cel = ET.SubElement(root, "channel", id=cid)
        for n in ch["names"] or [cid]:
            dn = ET.SubElement(cel, "display-name")
            dn.text = n
        if ch.get("icon"):
            ET.SubElement(cel, "icon", src=ch["icon"])
    for p in programmes:
        attrs = {"start": p["start"], "channel": p["channel"]}
        if p.get("stop"):
            attrs["stop"] = p["stop"]
        pel = ET.SubElement(root, "programme", attrs)
        t = ET.SubElement(pel, "title")
        t.text = p.get("title") or ""
        if p.get("desc"):
            d = ET.SubElement(pel, "desc")
            d.text = p["desc"]
        if p.get("category"):
            c = ET.SubElement(pel, "category")
            c.text = p["category"]
    tree = ET.ElementTree(root)
    tmp = path_gz.with_suffix(".xml")
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    with open(tmp, "rb") as fin, gzip.open(path_gz, "wb", compresslevel=6) as fout:
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            fout.write(chunk)
    tmp.unlink(missing_ok=True)


def merge_sources(
    sources: list[tuple[str, Path]],
    out_gz: Path,
    days: int,
    allow_ids: set[str] | None,
) -> dict:
    range_start, range_end = day_range(days)
    print(f"Range days={days}: {range_start.isoformat()} .. {range_end.isoformat()}")

    all_ch: dict[str, dict] = {}
    all_pr: list[dict] = []
    seen: set[str] = set()

    for tag, path in sources:
        if not path.exists():
            print(f"  skip missing {tag}: {path}")
            continue
        print(f"Loading {tag} {path} ...")
        ch, pr = load_filtered(path, range_start, range_end, allow_ids, skip_channel_ids=seen)
        print(f"  {tag}: +{len(ch)} channels, +{len(pr)} programmes")
        for cid, c in ch.items():
            all_ch[cid] = c
            seen.add(cid)
        all_pr.extend(pr)

    write_xmltv(out_gz, all_ch, all_pr)
    size = out_gz.stat().st_size
    print(f"Wrote {out_gz} ({size / 1e6:.1f} MB) channels={len(all_ch)} programmes={len(all_pr)}")
    return {"channels": len(all_ch), "programmes": len(all_pr), "size": size, "days": days}


def main():
    # Usage:
    #   merge_epg.py out.gz registry.json filter.txt src1.gz [src2.gz ...]
    # Defaults for repo layout:
    args = sys.argv[1:]
    if len(args) >= 4 and args[0].endswith((".gz", ".xml")) is False:
        # old style not used
        pass

    out = Path(args[0] if args else "epg/merged.xml.gz")
    registry = Path(args[1] if len(args) > 1 else "epg/channels.json")
    filter_path = Path(args[2] if len(args) > 2 else "epg/channels-filter.txt")
    source_files = [Path(a) for a in args[3:]] if len(args) > 3 else [
        Path("epg/1lot.xml.gz"),
        Path("epg/epgone.xml.gz"),
        Path("epg/stream4k.xml.gz"),
    ]

    sources: list[tuple[str, Path]] = []
    tags = ["1lot", "epgone", "stream4k", "extra"]
    for i, p in enumerate(source_files):
        tag = tags[i] if i < len(tags) else f"src{i}"
        sources.append((tag, p))

    for tag, p in sources:
        if not p.exists():
            print(f"Warning: missing {p}", file=sys.stderr)

    allow_ids = resolve_allow_ids(filter_path, registry, [p for _, p in sources])

    stats = merge_sources(sources, out, days=7, allow_ids=allow_ids)
    if stats["size"] > MAX_GZ_BYTES:
        print(f"Size {stats['size']/1e6:.1f} MB > {MAX_GZ_BYTES/1e6:.0f} MB — retry 3 days")
        stats = merge_sources(sources, out, days=3, allow_ids=allow_ids)

    meta = out.with_suffix(".meta.txt")
    en = len(allow_ids) if allow_ids is not None else "all"
    meta.write_text(
        f"days={stats['days']}\nchannels={stats['channels']}\n"
        f"programmes={stats['programmes']}\nsize_bytes={stats['size']}\n"
        f"allow_ids={en}\n",
        encoding="utf-8",
    )
    print("Done.")


if __name__ == "__main__":
    main()
