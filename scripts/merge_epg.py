#!/usr/bin/env python3
"""Merge XMLTV: filter-driven (all rows), 3 sources, 5-day horizon, groups.json."""
from __future__ import annotations

import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAYS = 5
SOURCE_ORDER = [
    ("1lot", "epg/1lot.xml.gz"),
    ("epgone", "epg/epgone.xml.gz"),
    ("stream4k", "epg/stream4k.xml.gz"),
]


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
    return start - timedelta(days=1), start + timedelta(days=4)


def norm_name(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\b(hd|fhd|uhd|4k|orig|sd)\b", "", s)
    s = re.sub(r"[^\wа-яёa-z0-9]+", "", s, flags=re.IGNORECASE)
    return s


def slug_id(name: str) -> str:
    n = norm_name(name) or "channel"
    return "noid:" + n[:80]


def parse_filter(path: Path) -> tuple[list[dict], list[dict]]:
    """Returns (channel entries, group list). Entries: name, id|None, group."""
    if not path.exists():
        print(f"Missing filter: {path}", file=sys.stderr)
        sys.exit(1)
    groups: list[dict] = []
    entries: list[dict] = []
    current_group = "Прочее"
    group_order = 0
    skip_groups = {"не покрыты", "источники"}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = line.strip()
        if not raw or (raw.startswith("#") and not raw.startswith("###")):
            continue
        if raw.startswith("###"):
            gname = raw.lstrip("#").strip()
            # drop trailing "| ..."
            if "|" in gname:
                gname = gname.split("|", 1)[0].strip()
            low = gname.lower()
            if any(s in low for s in skip_groups):
                current_group = None
            else:
                current_group = gname
                group_order += 1
                groups.append({"id": f"g{group_order}", "name": gname, "order": group_order})
            continue
        if current_group is None:
            continue
        if "|" not in raw:
            continue
        name, tid = raw.split("|", 1)
        name, tid = name.strip(), tid.strip()
        if not name:
            continue
        entries.append({"name": name, "id": tid or None, "group": current_group})
    print(f"Filter: {len(entries)} rows, {len(groups)} groups")
    return entries, groups


def load_epg(path: Path, range_start: datetime, range_end: datetime):
    """Return channels dict id->info, programmes list, name_index norm->list of ids."""
    channels: dict[str, dict] = {}
    programmes: list[dict] = []
    if not path.exists():
        return channels, programmes
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as f:
        for _event, elem in ET.iterparse(f, events=("end",)):
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "channel":
                cid = elem.get("id")
                if not cid:
                    elem.clear()
                    continue
                names = []
                icon = None
                for child in elem:
                    ct = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                    if ct == "display-name" and child.text:
                        names.append(child.text)
                    elif ct == "icon" and child.get("src") and not icon:
                        icon = child.get("src")
                channels[cid] = {"id": cid, "names": names or [cid], "icon": icon}
                elem.clear()
            elif tag == "programme":
                cid = elem.get("channel")
                start_s = elem.get("start")
                if not cid or not start_s:
                    elem.clear()
                    continue
                st = parse_xmltv_time(start_s)
                if st is None or st < range_start or st >= range_end:
                    elem.clear()
                    continue
                title = desc = category = ""
                for child in elem:
                    ct = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                    if ct == "title" and child.text and not title:
                        title = child.text
                    elif ct == "desc" and child.text and not desc:
                        desc = child.text
                    elif ct == "category" and child.text and not category:
                        category = child.text
                programmes.append({
                    "channel": cid,
                    "start": start_s,
                    "stop": elem.get("stop"),
                    "title": title,
                    "desc": desc,
                    "category": category,
                })
                elem.clear()
            # do not clear title/desc children early
    return channels, programmes


def build_name_index(channels: dict[str, dict]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = {}
    for cid, ch in channels.items():
        for n in ch.get("names") or []:
            nn = norm_name(n)
            if nn:
                idx.setdefault(nn, []).append(cid)
        nn = norm_name(cid)
        if nn:
            idx.setdefault(nn, []).append(cid)
    return idx


def write_xmltv(path_gz: Path, channels: dict, programmes: list) -> None:
    root = ET.Element("tv", generator_info_name="tv-programma-merge")
    for cid, ch in channels.items():
        cel = ET.SubElement(root, "channel", id=cid)
        for n in ch.get("names") or [cid]:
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
    groups_out = root / "epg" / "groups.json"

    entries, group_defs = parse_filter(filter_path)
    range_start, range_end = day_range()
    print(f"Days={DAYS}: {range_start.date()} .. {range_end.date()}")

    # Load sources in priority order; first wins for channel meta
    all_ch: dict[str, dict] = {}
    all_pr: list[dict] = []
    for tag, rel in SOURCE_ORDER:
        path = root / rel
        print(f"Loading {tag} ...")
        ch, pr = load_epg(path, range_start, range_end)
        print(f"  {len(ch)} channels, {len(pr)} programmes")
        for cid, c in ch.items():
            if cid not in all_ch:
                all_ch[cid] = c
        all_pr.extend(pr)

    name_idx = build_name_index(all_ch)
    pr_by_ch: dict[str, list[dict]] = {}
    for p in all_pr:
        pr_by_ch.setdefault(p["channel"], []).append(p)

    # Match filter rows → canonical channel ids (deduped)
    used_epg_ids: set[str] = set()
    out_channels: dict[str, dict] = {}
    # groups mapping for app
    g_channels: list[dict] = []
    stats = {"by_id": 0, "by_name": 0, "empty": 0, "dup_skip": 0}

    def attach(cid: str, names: list[str], icon, group: str, filter_name: str, how: str):
        if cid in out_channels:
            stats["dup_skip"] += 1
            # still record group membership if new
            g_channels.append({"id": cid, "name": filter_name, "group": group})
            return
        out_channels[cid] = {
            "id": cid,
            "names": names or [filter_name],
            "icon": icon,
        }
        used_epg_ids.add(cid)
        g_channels.append({"id": cid, "name": filter_name, "group": group})
        stats[how] += 1

    for e in entries:
        fid, fname, fgroup = e["id"], e["name"], e["group"]
        if fid and fid in all_ch:
            ch = all_ch[fid]
            attach(fid, ch["names"], ch.get("icon"), fgroup, fname, "by_id")
            continue
        # name match
        nn = norm_name(fname)
        candidates = name_idx.get(nn) or []
        # prefer unused epg id
        chosen = None
        for c in candidates:
            if c not in used_epg_ids:
                chosen = c
                break
        if chosen is None and candidates:
            chosen = candidates[0]
        if chosen and chosen in all_ch:
            ch = all_ch[chosen]
            attach(chosen, ch["names"], ch.get("icon"), fgroup, fname, "by_name")
            continue
        # empty channel from filter only
        cid = fid if fid else slug_id(fname)
        if cid in out_channels:
            stats["dup_skip"] += 1
            g_channels.append({"id": cid, "name": fname, "group": fgroup})
            continue
        attach(cid, [fname], None, fgroup, fname, "empty")

    out_programmes: list[dict] = []
    for cid in out_channels:
        out_programmes.extend(pr_by_ch.get(cid, []))

    write_xmltv(out, out_channels, out_programmes)
    size = out.stat().st_size

    groups_payload = {
        "version": 1,
        "groups": group_defs,
        "channels": g_channels,
    }
    groups_out.write_text(json.dumps(groups_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    meta = out.parent / "merged.meta.txt"  # NOT with_suffix(.gz) -> merged.xml.meta.txt
    # range_end is exclusive in day_range; last inclusive calendar day = end - 1 day
    last_day = (range_end - __import__("datetime").timedelta(days=1)).date().isoformat()
    meta.write_text(
        f"days={DAYS}\n"
        f"range_start={range_start.date().isoformat()}\n"
        f"range_end={last_day}\n"
        f"channels={len(out_channels)}\n"
        f"programmes={len(out_programmes)}\n"
        f"size_bytes={size}\n"
        f"filter_rows={len(entries)}\n"
        f"matched_by_id={stats['by_id']}\n"
        f"matched_by_name={stats['by_name']}\n"
        f"empty_epg={stats['empty']}\n"
        f"dup_skip={stats['dup_skip']}\n"
        f"groups={len(group_defs)}\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {out} ({size/1e6:.1f} MB) channels={len(out_channels)} "
        f"programmes={len(out_programmes)} by_id={stats['by_id']} by_name={stats['by_name']} empty={stats['empty']}"
    )
    print(f"Wrote {groups_out}")


if __name__ == "__main__":
    main()
