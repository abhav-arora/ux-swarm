"""Independent DOM assertions and clean-context reproduction."""
from datetime import datetime, date
from .discovery import capture, filter_control, isolated, visit
from .fixture import zone


def dated(value, tz):
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        stamp = datetime.fromisoformat(value)
        return (stamp.astimezone(tz) if stamp.tzinfo else stamp).date()
    except (TypeError, ValueError):
        return None


async def visible_records(page):
    return await page.evaluate("""() => {
      const visible = e => e && e.getClientRects().length && getComputedStyle(e).visibility==='visible'
        && getComputedStyle(e).opacity!=='0';
      const cards=[...document.querySelectorAll('article,[data-event],.event-card,li:has(time)')].filter(visible);
      const records=cards.length ? cards : [...document.querySelectorAll('time')].filter(visible).map(t=>t.parentElement);
      return records.map(card=>{
        const time=[...card.querySelectorAll('time')].find(visible);
        const title=[...card.querySelectorAll('h1,h2,h3,h4,[role=heading],a')].find(visible);
        return {title:title?.innerText.trim()||'',label:time?.innerText.trim()||'',date:time?.dateTime||''};
      });
    }""")


def future(records, now):
    if not records:
        return False
    for r in records:
        day = dated(r["date"], now.tzinfo)
        if not (r["title"].strip() and r["label"].strip() and day and day > now.date()):
            return False
    return True


async def verify(page, case, feature, settings):
    checks = {}
    tz = zone(settings.timezone)
    for check in case.checks:
        if check == "destination":
            checks[check] = page.url == feature.url
        elif check == "heading":
            headings = await page.locator("h1:visible,h2:visible,[role=heading]:visible").all_inner_texts()
            checks[check] = bool(feature.heading) and any(h.strip() == feature.heading for h in headings)
        elif check == "readable":
            records = await visible_records(page)
            checks[check] = any(r["title"] and r["label"] and dated(r["date"], tz) for r in records)
        elif check == "filter_active":
            control = filter_control(page, feature.name)
            checks[check] = await control.count() > 0 and await control.evaluate(
                """e=> ['aria-pressed','aria-selected','aria-current'].some(a=>e.getAttribute(a)==='true')""")
        elif check == "future_list":
            checks[check] = future(await visible_records(page), datetime.now(tz))
        else:
            checks[check] = False
    return checks


async def reproduce(browser, case, feature, settings, folder, tag):
    async with isolated(browser, settings) as (page, _, _):
        status = await visit(page, feature.start)
        if status >= 400:
            return {"status": status, "confirmed": False}
        if feature.kind == "upcoming":
            control = filter_control(page, feature.name)
            if await control.evaluate("e=>!!e.closest('form')"):
                return {"confirmed":False}
            await control.click()
        elif feature.kind in ("detail", "navigation"):
            link = page.get_by_role("link", name=feature.name, exact=True).first
            if await link.evaluate("e=>e.href") != feature.url:
                return {"confirmed": False}
            await link.click()
        await page.wait_for_timeout(400)
        checks = await verify(page, case, feature, settings)
        image = await capture(page, folder, tag+"-replay")
        # A site defect requires positive evidence. Missing semantic markup or a
        # different heading alone is insufficient to attribute a bug.
        confirmed = False
        detail = ""
        if feature.kind == "upcoming" and checks.get("filter_active"):
            tz = zone(settings.timezone)
            today = datetime.now(tz).date()
            for r in await visible_records(page):
                day = dated(r["date"],tz)
                if r["title"] and r["label"] and day and day <= today:
                    confirmed = True
                    detail = "A non-future event remained visible after activating Upcoming."
                    break
        return {"checks":checks, "confirmed":confirmed, "screenshot":image,
                "steps":[feature.start, feature.action, "Inspect " + ", ".join(case.checks)],
                "detail":detail}
