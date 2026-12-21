"""Задачи из Notion с датой -> tasks.ics в секретном gist.

Репозиторий публичный, поэтому названия задач никогда не печатаются в лог
и не сохраняются в репозиторий.
"""
import json
import os
import urllib.request
from datetime import date, datetime, timedelta, timezone

DATABASE_ID = "3bb212c1e43f82a48c7f01ca1f9ad61f"


def request(url, token, payload=None, method="POST", extra=None):
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
               "User-Agent": "notion-tasks-ics", **(extra or {})}
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def fetch_tasks(token):
    url = f"https://api.notion.com/v1/databases/{DATABASE_ID}/query"
    body = {"page_size": 100, "filter": {"and": [
        {"property": "Completed", "checkbox": {"equals": False}},
        {"property": "Due Date", "date": {"is_not_empty": True}},
    ]}}
    while True:
        page = request(url, token, body, extra={"Notion-Version": "2022-06-28"})
        yield from page["results"]
        if not page.get("has_more"):
            return
        body["start_cursor"] = page["next_cursor"]


def escape(text):
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r", "").replace("\n", "\\n"))


def fold(line):
    """Строки .ics не длиннее 75 байт, без разрыва символов UTF-8."""
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode()) > 75:
            out.append(cur)
            cur = " "
        cur += ch
    out.append(cur)
    return "\r\n".join(out)


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def build_ics(pages, include_work):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//notion-tasks//RU",
             "CALSCALE:GREGORIAN", "X-WR-CALNAME:Задачи"]
    count = 0
    for page in pages:
        props = page["properties"]
        cats = {c["name"] for c in props["Category"]["multi_select"]}
        # Без категории не выгружаем: там может оказаться рабочее.
        if not include_work and (not cats or "Work" in cats):
            continue
        title = "".join(t["plain_text"] for t in props["To-do"]["title"]) or "Без названия"
        due = props["Due Date"]["date"]
        start, end = due["start"], due.get("end")
        if "T" in start:
            begin = utc(start)
            finish = utc(end) if end else begin + timedelta(minutes=30)
            when = [f"DTSTART:{begin:%Y%m%dT%H%M%SZ}", f"DTEND:{finish:%Y%m%dT%H%M%SZ}"]
        else:
            begin = date.fromisoformat(start)
            finish = date.fromisoformat((end or start)[:10]) + timedelta(days=1)
            when = [f"DTSTART;VALUE=DATE:{begin:%Y%m%d}", f"DTEND;VALUE=DATE:{finish:%Y%m%d}"]
        lines += ["BEGIN:VEVENT", f"UID:{page['id']}@notion-tasks", f"DTSTAMP:{stamp}",
                  *when, f"SUMMARY:{escape('☐ ' + title)}", "END:VEVENT"]
        count += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n", count


def main():
    pages = fetch_tasks(os.environ["NOTION_TOKEN"])
    ics, count = build_ics(pages, os.environ.get("INCLUDE_WORK") == "1")
    request(f"https://api.github.com/gists/{os.environ['GIST_ID']}", os.environ["GIST_TOKEN"],
            {"files": {"tasks.ics": {"content": ics}}}, method="PATCH")
    print(f"Выгружено задач: {count}")


if __name__ == "__main__":
    main()
