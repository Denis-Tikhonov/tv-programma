#!/usr/bin/env python3
"""Interactive editor for epg/channels.json (enabled on/off). Does not delete channels."""
from __future__ import annotations

import json
import re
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


def stats(channels: list) -> str:
    on = sum(1 for c in channels if c.get("enabled", True))
    return f"всего {len(channels)}, on={on}, off={len(channels) - on}"


def name_of(c: dict) -> str:
    names = c.get("names") or []
    return names[0] if names else c.get("id", "?")


def help_text() -> None:
    print(
        """
Команды:
  Enter / y     — следующий (ничего не менять)
  n / off       — выключить (enabled=false)
  o / on        — включить (enabled=true)
  t             — переключить on/off
  s <текст>     — найти по имени/id (подстрока)
  only on|off|all — фильтр просмотра
  bulk off <маска> — выключить все, где имя/id содержит маску (без учёта регистра)
  bulk on <маска>  — включить по маске
  p             — показать текущий канал ещё раз
  stat          — статистика
  w / save      — сохранить
  q             — сохранить и выход
  q!            — выход без сохранения
  h             — эта справка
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

    print(f"Редактор: {path}")
    print(stats(channels))
    help_text()

    view = "all"  # all | on | off
    dirty = False
    i = 0

    def filtered_indices() -> list[int]:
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

    fi = 0
    indices = filtered_indices()

    while True:
        indices = filtered_indices()
        if not indices:
            print(f"Нет каналов в режиме view={view}. Команда: only all")
            cmd = input("> ").strip()
        else:
            if fi >= len(indices):
                fi = 0
                print("--- круг просмотра завершён, с начала ---")
            i = indices[fi]
            c = channels[i]
            en = "ON " if c.get("enabled", True) else "OFF"
            src = ",".join(c.get("sources") or [])
            print(f"\n[{fi + 1}/{len(indices)}] [{en}] {name_of(c)}")
            print(f"  id: {c.get('id')}  sources: {src}")
            if len(c.get("names") or []) > 1:
                print(f"  aka: {', '.join(c['names'][1:6])}")
            cmd = input("[y/n/t/s/stat/w/q/h] > ").strip()

        low = cmd.lower()
        if low in ("", "y", "yes"):
            fi += 1
            continue
        if low in ("n", "off"):
            channels[i]["enabled"] = False
            dirty = True
            print("  → OFF")
            fi += 1
            continue
        if low in ("o", "on"):
            channels[i]["enabled"] = True
            dirty = True
            print("  → ON")
            fi += 1
            continue
        if low in ("t", "toggle"):
            channels[i]["enabled"] = not channels[i].get("enabled", True)
            dirty = True
            print("  →", "ON" if channels[i]["enabled"] else "OFF")
            fi += 1
            continue
        if low == "p":
            continue
        if low == "stat":
            print(stats(channels))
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
            print(f"  изменено: {n} → {'ON' if turn_on else 'OFF'}")
            print(stats(channels))
            continue
        if low in ("w", "save"):
            data["channels"] = channels
            save(path, data)
            dirty = False
            continue
        if low == "q":
            if dirty:
                data["channels"] = channels
                save(path, data)
            print(stats(channels))
            break
        if low in ("q!", "quit!"):
            print("Без сохранения.")
            break
        print("Неизвестная команда, h — справка")


if __name__ == "__main__":
    main()
