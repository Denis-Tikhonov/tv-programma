#!/usr/bin/env python3
"""Interactive editor for epg/channels.json (enabled on/off). Does not delete channels.

Order: ON block first, OFF block after (for easier review).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path: Path, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"Saved {path}")


def name_of(c: dict) -> str:
    names = c.get("names") or []
    return names[0] if names else c.get("id", "?")


def sort_on_then_off(channels: list) -> None:
    """ON first, then OFF; within each block by display name."""
    def key(c: dict):
        return (name_of(c).lower(), c.get("id") or "")

    on = sorted((c for c in channels if c.get("enabled", True)), key=key)
    off = sorted((c for c in channels if not c.get("enabled", True)), key=key)
    channels[:] = on + off


def stats(channels: list) -> str:
    on = sum(1 for c in channels if c.get("enabled", True))
    return f"всего {len(channels)}, on={on}, off={len(channels) - on}"


def first_off_index(channels: list) -> int | None:
    for i, c in enumerate(channels):
        if not c.get("enabled", True):
            return i
    return None


def help_text() -> None:
    print(
        """
Команды:
  Enter / y     — следующий (ничего не менять)
  n / off       — выключить (enabled=false), канал уходит в блок OFF
  o / on        — включить (enabled=true), канал уходит в блок ON
  t             — переключить on/off
  f             — перейти к началу блока OFF
  b             — в начало списка (блок ON)
  s <текст>     — найти по имени/id (подстрока)
  only on|off|all — фильтр просмотра
  bulk off <маска> — выключить все по маске (имя/id)
  bulk on <маска>  — включить по маске
  r             — пересортировать ON→OFF сейчас
  p             — показать текущий канал ещё раз
  stat          — статистика
  w / save      — сохранить (с порядком ON, затем OFF)
  q             — сохранить и выход
  q!            — выход без сохранения
  h             — эта справка

Порядок в файле и в режиме all: сначала все ON, потом все OFF.
""".strip()
    )


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "epg/channels.json")
    if not path.exists():
        print(f"Нет файла: {path}", file=sys.stderr)
        print("Сначала запустите workflow или: python3 scripts/update_channels_json.py")
        sys.exit(1)

    data = load(path)
    channels = data.get("channels") or []
    if not channels:
        print("Список каналов пуст. Обновите JSON из архивов (update_channels_json.py / workflow).")
        sys.exit(0)

    # Удобный порядок при открытии
    sort_on_then_off(channels)
    data["channels"] = channels

    print(f"Редактор: {path}")
    print(stats(channels))
    off_i = first_off_index(channels)
    if off_i is not None:
        print(f"Блок OFF начинается с позиции {off_i + 1} (команда f)")
    else:
        print("Блок OFF пуст")
    help_text()

    view = "all"  # all | on | off
    dirty = False

    def filtered_indices() -> list[int]:
        # channels already ON then OFF; filter preserves that order
        out = []
        for idx, c in enumerate(channels):
            en = c.get("enabled", True)
            if view == "all":
                out.append(idx)
            elif view == "on" and en:
                out.append(idx)
            elif view == "off" and not en:
                out.append(idx)
        return out

    def resort_keep_id(current_id: str | None) -> int:
        """Re-sort ON/OFF; return new filtered index for current_id (or 0)."""
        sort_on_then_off(channels)
        indices = filtered_indices()
        if current_id:
            for fi, idx in enumerate(indices):
                if channels[idx].get("id") == current_id:
                    return fi
        return 0

    fi = 0

    while True:
        indices = filtered_indices()
        if not indices:
            print(f"Нет каналов в режиме view={view}. Команда: only all")
            cmd = input("> ").strip()
            i = 0
            current_id = None
        else:
            if fi >= len(indices):
                fi = 0
                print("--- круг просмотра завершён, с начала ---")
            if fi < 0:
                fi = 0
            i = indices[fi]
            c = channels[i]
            current_id = c.get("id")
            en = "ON " if c.get("enabled", True) else "OFF"
            src = ",".join(c.get("sources") or [])
            off_at = first_off_index(channels)
            block = "ON" if c.get("enabled", True) else "OFF"
            print(f"\n[{fi + 1}/{len(indices)}] [{en}] ({block}) {name_of(c)}")
            print(f"  id: {c.get('id')}  sources: {src}")
            if off_at is not None and view == "all":
                print(f"  (OFF с #{off_at + 1}, клавиша f)")
            if len(c.get("names") or []) > 1:
                print(f"  aka: {', '.join(c['names'][1:6])}")
            cmd = input("[y/n/t/f/b/s/stat/w/q/h] > ").strip()

        low = cmd.lower()
        if low in ("", "y", "yes"):
            fi += 1
            continue
        if low in ("n", "off"):
            if indices:
                channels[i]["enabled"] = False
                dirty = True
                print("  → OFF")
                # канал уезжает в блок OFF; на этом месте — следующий ON
                fi = resort_keep_id(None)
                # остаёмся на той же позиции в ON-блоке (бывший следующий)
                # after sort, former next ON is at same fi if we were in ON section
                sort_on_then_off(channels)
                indices = filtered_indices()
                # find first ON at or after previous visual position is hard; stay at fi capped
                if fi >= len(indices):
                    fi = max(0, len(indices) - 1)
            continue
        if low in ("o", "on"):
            if indices:
                channels[i]["enabled"] = True
                dirty = True
                print("  → ON")
                sort_on_then_off(channels)
                indices = filtered_indices()
                if fi >= len(indices):
                    fi = max(0, len(indices) - 1)
            continue
        if low in ("t", "toggle"):
            if indices:
                channels[i]["enabled"] = not channels[i].get("enabled", True)
                dirty = True
                print("  →", "ON" if channels[i]["enabled"] else "OFF")
                sort_on_then_off(channels)
                indices = filtered_indices()
                if fi >= len(indices):
                    fi = max(0, len(indices) - 1)
            continue
        if low == "f":
            # к началу блока OFF
            sort_on_then_off(channels)
            indices = filtered_indices()
            if view == "off":
                fi = 0
                print("→ начало view=off")
            else:
                off_i = first_off_index(channels)
                if off_i is None:
                    print("Блок OFF пуст")
                else:
                    # fi among filtered indices
                    try:
                        fi = indices.index(off_i)
                    except ValueError:
                        fi = 0
                    print(f"→ блок OFF (#{fi + 1}/{len(indices)})")
            continue
        if low == "b":
            fi = 0
            print("→ начало списка")
            continue
        if low == "r":
            sort_on_then_off(channels)
            dirty = True
            fi = resort_keep_id(current_id)
            print("Пересортировано ON → OFF,", stats(channels))
            continue
        if low == "p":
            continue
        if low == "stat":
            sort_on_then_off(channels)
            print(stats(channels))
            off_i = first_off_index(channels)
            print(f"OFF с позиции {off_i + 1 if off_i is not None else '—'}")
            continue
        if low == "h":
            help_text()
            continue
        if low.startswith("only "):
            mode = low.split(None, 1)[1].strip()
            if mode in ("on", "off", "all"):
                view = mode
                fi = 0
                print(f"view={view}, {stats(channels)}")
            else:
                print("only on|off|all")
            continue
        if low.startswith("s "):
            q = cmd[2:].strip().lower()
            hits = [
                (idx, channels[idx])
                for idx in range(len(channels))
                if q in (channels[idx].get("id") or "").lower()
                or any(q in (n or "").lower() for n in (channels[idx].get("names") or []))
            ]
            print(f"Найдено: {len(hits)}")
            for idx, ch in hits[:30]:
                mark = "ON" if ch.get("enabled", True) else "OFF"
                print(f"  [{mark}] {name_of(ch)} ({ch.get('id')})")
            if len(hits) > 30:
                print(f"  ... ещё {len(hits) - 30}")
            continue
        if low.startswith("bulk off ") or low.startswith("bulk on "):
            parts = cmd.split(None, 2)
            if len(parts) < 3:
                print("bulk off|on <маска>")
                continue
            turn_on = parts[1].lower() == "on"
            mask = parts[2].strip().lower()
            n = 0
            for ch in channels:
                blob = (ch.get("id") or "") + " " + " ".join(ch.get("names") or [])
                if mask in blob.lower():
                    ch["enabled"] = turn_on
                    n += 1
            dirty = True
            sort_on_then_off(channels)
            print(f"  изменено: {n} → {'ON' if turn_on else 'OFF'}")
            print(stats(channels))
            fi = 0
            continue
        if low in ("w", "save"):
            sort_on_then_off(channels)
            data["channels"] = channels
            save(path, data)
            dirty = False
            continue
        if low == "q":
            sort_on_then_off(channels)
            data["channels"] = channels
            if dirty or True:
                # always write ordered list on normal quit
                save(path, data)
            print(stats(channels))
            break
        if low in ("q!", "quit!"):
            print("Без сохранения.")
            break
        print("Неизвестная команда, h — справка")


if __name__ == "__main__":
    main()
