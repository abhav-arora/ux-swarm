"""In-memory, same-origin Playwright fixture. No HTTP listener or external assets."""
from datetime import datetime, timedelta, timezone as tz
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

ROOT = "https://events.test/"


def zone(name):
    # Windows may lack the optional IANA database. India has no DST.
    if name == "Asia/Kolkata":
        return tz(timedelta(hours=5, minutes=30))
    return tz.utc if name == "UTC" else ZoneInfo(name)


def fixture(url, broken=False, timezone="Asia/Kolkata"):
    path = urlsplit(url).path
    today = datetime.now(zone(timezone)).date()
    events = [("data", "Data Science Workshop", 3), ("design", "Design Meetup", 10),
              ("archive", "Winter Hackathon", -8)]
    cards = "".join(
        f'<article data-period="{"future" if n > 0 else "past"}">'
        f'<h2><a href="/event/{slug}">{title}</a></h2>'
        f'<time datetime="{today + timedelta(days=n)}">{today + timedelta(days=n):%d %b %Y}</time></article>'
        for slug, title, n in events)
    status = 200
    if path == "/":
        body = f"""<h1>Campus events</h1>
        <nav aria-label="Filter events"><button type="button" aria-pressed="false"
          onclick="filterEvents(this)">Upcoming</button>
        <button type="button" aria-pressed="true" onclick="filterEvents(this)">All events</button></nav>
        <section>{cards}</section>
        <footer><a href="/admin">Admin</a> <a href="/">Home</a>
        <a href="https://outside.invalid/" target="_blank">External</a></footer>
        <script>
        function filterEvents(button) {{
          for (let el of document.querySelectorAll('button')) el.setAttribute('aria-pressed',el===button);
          for (let item of document.querySelectorAll('article'))
            item.hidden = {str(not broken).lower()} && button.textContent==='Upcoming' && item.dataset.period==='past';
        }}</script>"""
    elif path == "/admin":
        status, body = 403, "<h1>Staff sign in required</h1><a href='/'>Back to events</a>"
    else:
        body = ""
        for slug, title, n in events:
            if path == "/event/" + slug:
                body = (f"<h1>{title}</h1><time datetime='{today + timedelta(days=n)}'>"
                        f"{today + timedelta(days=n):%d %b %Y}</time><p>Auditorium • IIT Patna</p>"
                        "<a href='/'>Back to events</a>")
        if not body:
            status, body = 404, "<h1>Missing</h1>"
    return status, """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Campus events</title>
    <style>body{font:17px system-ui;background:#130f1a;color:#fff;margin:5% auto;padding:0 6%;max-width:750px}
    button,article{border:1px solid #503048;background:#251929;color:white;border-radius:12px;padding:14px}
    button{cursor:pointer;font:inherit}button[aria-pressed=true]{background:#ba164f}
    h2{margin:0 0 6px;font-size:20px}article{margin:12px 0}
    a{color:#fda8cb}footer a{margin-right:15px}time{color:#d4b8ff}
    :focus-visible{outline:3px solid #d1a2ff;outline-offset:3px}</style><main>""" + body + "</main></html>"
