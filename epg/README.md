# EPG и реестр каналов

## Файлы

| Файл | Назначение |
|------|------------|
| `1lot.xml.gz` | Сырой EPG (workflow) |
| `gabbarit.xml.gz` | Сырой EPG (workflow) |
| `merged.xml.gz` | Объединённый EPG для приложения |
| `channels.json` | Реестр каналов: `enabled` on/off |
| `merged.meta.txt` | Статистика последней сборки |

## `channels.json`

- **Один** общий список (не по архивам).
- Новые каналы из исходников при обновлении workflow → `"enabled": true`.
- Уже известные id → `enabled` **не сбрасывается**.
- Merge включает только `enabled: true`.

## Локальный редактор

```bash
# из корня репозитория
python3 scripts/edit_channels.py epg/channels.json
```

Команды в редакторе: см. подсказку при запуске (`h`).

После правок: `git add epg/channels.json && git commit && git push`  
либо дождитесь следующего Run workflow — merge уже с вашими маркерами.

## Порядок в JSON

Каналы всегда в порядке: **сначала enabled=true (ON), затем enabled=false (OFF)**.

В редакторе: **`f`** — к началу блока OFF, **`b`** — в начало (ON).
