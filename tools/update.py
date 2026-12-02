#!/usr/bin/env python3
"""Автообновление расписания поезда 325Е на статической странице.

Берёт актуальную таблицу остановок с tutu.ru, сравнивает с данными внутри
index.html и, если время изменилось, переписывает массив DATA.
Даты (дни) сохраняются: меняется только время в пределах суток, а при
сдвиге через полночь день корректируется, чтобы порядок станций остался
возрастающим.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

URL = "https://www.tutu.ru/poezda/print/view_d.php?np=b10d32&date=06.12.2026"
PAGE = "index.html"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TZ = timezone(timedelta(hours=3))
TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ru-RU,ru;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = resp.read()

    # Заголовок сервера врёт: страница в cp1251, хотя заявлена utf-8.
    # Поэтому определяем кодировку по содержимому, а не по заголовку.
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def parse_stops(page: str):
    text = re.sub(r"(?is)<script.*?</script>", "", page)
    text = re.sub(r"(?is)<style.*?</style>", "", text)
    text = text.replace("</td>", "|").replace("</tr>", "###ROW###")
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)

    stops = {}
    for row in text.split("###ROW###"):
        if "|" not in row:
            continue
        cells = [c.strip() for c in row.split("|")]
        name_idx = -1
        for i, c in enumerate(cells):
            if not c or c == "Россия" or c.endswith("км"):
                continue
            if re.search(r"[А-Яа-яЁё]", c):
                name_idx = i
                break
        if name_idx < 0:
            continue
        name = cells[name_idx]
        if name in ("Станция", "В пути", "Прибытие", "Отправление", "Стоянка", "Километраж"):
            continue
        arr = cells[name_idx + 1] if name_idx + 1 < len(cells) else ""
        dep = cells[name_idx + 3] if name_idx + 3 < len(cells) else ""
        if not TIME_RE.match(arr or ""):
            arr = None
        if not TIME_RE.match(dep or ""):
            dep = None
        if not arr and not dep:
            continue
        stops[name] = (arr, dep)
    return stops


def load_data(page: str):
    m = re.search(r"const DATA = (\[.*?\]);", page, re.S)
    if not m:
        raise SystemExit("не нашёл массив DATA в index.html")
    return json.loads(m.group(1)), m


def with_time(iso: str, hhmm: str) -> datetime:
    base = datetime.fromisoformat(iso)
    h, m = map(int, hhmm.split(":"))
    return base.replace(hour=h, minute=m, second=0, microsecond=0)


def main() -> int:
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    data, match = load_data(page)

    live = parse_stops(fetch(URL))
    if len(live) < 40:
        print(f"остановок распознано мало ({len(live)}), страницу не трогаю")
        return 0

    changed = []
    prev_dep = None
    for stop in data:
        name = stop["n"]
        if name not in live:
            continue
        arr_t, dep_t = live[name]

        if stop.get("a") and arr_t:
            new_a = with_time(stop["a"], arr_t)
            if prev_dep and new_a <= prev_dep:
                while new_a <= prev_dep:
                    new_a += timedelta(days=1)
            if new_a.isoformat() != datetime.fromisoformat(stop["a"]).isoformat():
                changed.append(f"{name}: прибытие {stop['a'][11:16]} → {arr_t}")
            stop["a"] = new_a.isoformat()

        if stop.get("d") and dep_t:
            anchor = datetime.fromisoformat(stop["a"]) if stop.get("a") else prev_dep
            new_d = with_time(stop["d"], dep_t)
            if anchor and new_d <= anchor:
                while new_d <= anchor:
                    new_d += timedelta(days=1)
            if new_d.isoformat() != datetime.fromisoformat(stop["d"]).isoformat():
                changed.append(f"{name}: отправление {stop['d'][11:16]} → {dep_t}")
            stop["d"] = new_d.isoformat()
            prev_dep = new_d

    if not changed:
        print("изменений нет")
        return 0

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    page = page[:match.start(1)] + payload + page[match.end(1):]
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)

    print("обновлено остановок, изменения:")
    for line in changed:
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
