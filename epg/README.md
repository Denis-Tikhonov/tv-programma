# EPG v1.6.2

## В репозитории

- `channels-filter.txt` — эталон (вручную)
- `merged.xml.gz` — итог для приложения
- `merged.meta.txt` — в т.ч. `range_start`, `range_end`
- `groups.json` — группы для UI

Сырые `1lot` / `epgone` / `stream4k` **не хранятся** в git (только на runner при сборке).

## Сборка

```bash
python3 scripts/merge_epg.py .
```
