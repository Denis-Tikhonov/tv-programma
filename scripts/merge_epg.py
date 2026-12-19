#!/usr/bin/env python3
"""Merge XMLTV from 1lot > epgone > stream4k.
Allow-list: non-empty tvg-id from epg/channels-filter.txt only.
Horizon: 5 days (yesterday + today + 3 forward).
"""
from __future__ import annotations

import gzip
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAYS = 5  # yesterday .. today+3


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


def day_range() -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    # yesterday + today + 3 forward = 5 days
    return start - timedelta(days=1), start + timedelta(days=4)


def parse_filter_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    if not path.exists():
        print(f"Missing filter: {path}", file=sys.stderr)
        sys.exit(1)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "|" not in line:
            continue
        _name, tid = line.split("|", 1)
        tid = tid.strip()
        if tid:
            ids.add(tid)
    print(f"Filter {path.name}: {len(ids)} channel ids")
    return ids


def load_filtered(
    path: Path,
    range_start: datetime,
    range_end: datetime,
    allow_ids: set[str],
    skip_ids: set[str],
) -> tuple[dict[str, dict], list[dict]]:
    channels: dict[str, dict] = {}
    programmes: list[dict] = []
    if not path.exists():
        print(f"  missing {path}")
        return channels, programmes
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as f:
        for _event, elem in ET.iterparse(f, events=("end",)):
            tag = elem.tag
            if tag == "channel":
                cid = elem.get("id")
                if not cid or cid in skip_ids or cid not in allow_ids:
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
                if not cid or not start_s or cid in skip_ids or cid not in allow_ids:
                    elem.clear()
                    continue
                st = parse_xmltv_time(start_s)
                if st is None or st < range_start or st >= range_end:
                    elem.clear()
                    continue
                title_el = elem.find("title")
                desc_el = elem.find("desc")
                cat_el = elem.find("category")
                programmes.append({
                    "channel": cid,
                    "start": start_s,
                    "stop": elem.get("stop"),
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


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    filter_path = root / "epg" / "channels-filter.txt"
    out = root / "epg" / "merged.xml.gz"
    sources = [
        ("1lot", root / "epg" / "1lot.xml.gz"),
        ("epgone", root / "epg" / "epgone.xml.gz"),
        ("stream4k", root / "epg" / "stream4k.xml.gz"),
    ]

    allow_ids = parse_filter_ids(filter_path)
    range_start, range_end = day_range()
    print(f"Days={DAYS}: {range_start.isoformat()} .. {range_end.isoformat()}")

    all_ch: dict[str, dict] = {}
    all_pr: list[dict] = []
    seen: set[str] = set()

    for tag, path in sources:
        print(f"Loading {tag} ...")
        ch, pr = load_filtered(path, range_start, range_end, allow_ids, seen)
        print(f"  +{len(ch)} channels, +{len(pr)} programmes")
        for cid, c in ch.items():
            all_ch[cid] = c
            seen.add(cid)
        all_pr.extend(pr)

    missing = sorted(allow_ids - seen)
    print(f"In filter but not in any EPG: {len(missing)}")
    if missing[:20]:
        print("  sample:", ", ".join(missing[:20]))

    write_xmltv(out, all_ch, all_pr)
    size = out.stat().st_size
    meta = out.with_suffix(".meta.txt")
    meta.write_text(
        f"days={DAYS}\n"
        f"channels={len(all_ch)}\n"
        f"programmes={len(all_pr)}\n"
        f"size_bytes={size}\n"
        f"filter_ids={len(allow_ids)}\n"
        f"missing_in_epg={len(missing)}\n",
        encoding="utf-8",
    )
    print(f"Wrote {out} ({size / 1e6:.1f} MB), channels={len(all_ch)}, programmes={len(all_pr)}")


if __name__ == "__main__":
    main()
