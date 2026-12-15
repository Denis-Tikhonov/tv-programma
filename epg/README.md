# EPG (v1.5 — три источника + фильтр)

## Источники (приоритет при merge)

1. `1lot.xml.gz` — https://1lot.tv/epg/epg.xml.gz  
2. `epgone.xml.gz` — http://cdn.epg.one/epg.xml.gz  
3. `stream4k.xml.gz` — http://epg.stream4k.biz:9080/public/epg.xml.gz  

Канал с тем же `id` берётся у источника с **более высоким** приоритетом.

## Фильтр

`channels-filter.txt` — формат `Название | tvg-id` (вариант A из плейлистов).

- Строки **с tvg-id** задают allow-list id.  
- Workflow с `--strict-filter`: в `channels.json` **enabled=true** только id из фильтра (остальные off).  
- Merge берёт только `enabled: true` из `channels.json`.

## Файлы

| Файл | Назначение |
|------|------------|
| `channels-filter.txt` | Эталон из плейлистов |
| `channels.json` | on/off + метаданные (кураторство) |
| `merged.xml.gz` | Итог для приложения |
| `*.xml.gz` сырые | Отладка / запасные пресеты в UI |

## Локально

```bash
python3 scripts/update_channels_json.py . --strict-filter
python3 scripts/edit_channels.py epg/channels.json
python3 scripts/merge_epg.py epg/merged.xml.gz epg/channels.json epg/channels-filter.txt \
  epg/1lot.xml.gz epg/epgone.xml.gz epg/stream4k.xml.gz
```
