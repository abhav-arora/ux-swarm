"""Bounded read-only discovery and shared browser policy."""
import asyncio
import re
from collections import deque
from contextlib import asynccontextmanager
from urllib.parse import urlsplit, unquote, parse_qsl, urljoin
from playwright.async_api import Error as BrowserError

from .contracts import Evidence, Feature
from .fixture import ROOT, fixture

UNSAFE = re.compile(r"logout|sign[-_ ]?out|delete|remove|unsubscribe|revoke|confirm|pay(?:ment)?|purchase|checkout|activate|reset|toggle|destroy|cancel|submit|register|join|subscribe|download|invite|publish|sign[-_ ]?up", re.I)
SECRET = re.compile(r"(?:bearer\s+\S+|(?:token|key|pass\w*|secret|cookie|authorization)\s*[:=]\s*\S+|\S+@\S+\.\S+|[\w-]{32,}|https?://\S+\?\S+)", re.I)
ACTIVE = re.compile(r"^upcoming(?: events)?$", re.I)
PRIVATE = re.compile(r"token|secret|pass(?:word|code)?|key|auth|signature|sess(?:ion)?(?:id)?|cookie|^sig$|^code$|credential|bearer|^jwt$|^otp$", re.I)


def redact(value):
    return SECRET.sub("[redacted]", value)[:600]


def origin(url):
    parts = urlsplit(url)
    if (parts.scheme not in ("http", "https") or not parts.hostname or
            parts.username is not None or parts.password is not None or
            re.search(r"[\s\\]", url) or "%" in parts.netloc):
        raise ValueError("Expected an HTTP(S) URL without credentials")
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def allowed(base, url):
    try:
        p = urlsplit(url)
        if origin(base) != origin(url) or len(url)>2048 or p.port == 0:
            return False
        for part in (p.path,p.query,p.fragment):
            decoded = unquote(unquote(part))
            if (SECRET.search(decoded) or UNSAFE.search(decoded) or
                    re.search(r"[\x00-\x1f\\]",decoded)):
                return False
            if part:
                for name,_ in parse_qsl(decoded.split("?")[-1],keep_blank_values=True,max_num_fields=60):
                    if PRIVATE.search(name) and "=" in decoded:
                        return False
        return True
    except ValueError:
        return False


def normalize_target(value):
    """Accept browser links, domains and local development addresses."""
    if not isinstance(value,str) or not value.strip():
        raise ValueError("Empty target")
    url = value.strip()
    if url in ("fixture","broken"):
        return url
    if "://" not in url:
        local = re.match(r"^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:/|$)",url,re.I)
        url = ("http://" if local else "https://") + url
    p = urlsplit(url)
    if not allowed(url,url) or not p.hostname or not re.fullmatch(r"[\w.:-]+",p.hostname):
        raise ValueError("Invalid or sensitive URL")
    return p._replace(path=p.path or "/").geturl()


def start_url(settings):
    if settings.target in ("fixture", "broken"):
        return ROOT
    if not allowed(settings.target, settings.target):
        raise ValueError("Use a read-only HTTP(S) page without credentials or sensitive parameters")
    p = urlsplit(settings.target)
    return p._replace(path=p.path or "/").geturl()


@asynccontextmanager
async def isolated(browser, settings, width=1280):
    root = start_url(settings)
    context = await browser.new_context(service_workers="block", accept_downloads=False,
                                        viewport={"width": width, "height": 800})
    try:
        context.set_default_timeout(4500)
        page = await context.new_page()
        network, errors = [], []

        async def guard(route):
            req = route.request
            if req.method not in ("GET", "HEAD") or not allowed(root, req.url):
                return await route.abort()
            if req.is_navigation_request():
                try:
                    if req.frame != page.main_frame:
                        return await route.abort()
                except BrowserError:
                    return await route.abort()
            if settings.target in ("fixture", "broken"):
                status, html = fixture(req.url, settings.target == "broken", settings.timezone)
                return await route.fulfill(status=status, content_type="text/html; charset=utf-8", body=html)
            # Playwright route.continue_ follows redirects without routing subsequent hops.
            response = await route.fetch(max_redirects=0, timeout=7000)
            try:
                if (response.status in (301,302,303,307,308) and req.is_navigation_request()
                        and response.headers.get("location")):
                    destination = urljoin(req.url,response.headers["location"])
                    if allowed(root,destination) and destination.isascii():
                        # An explicit new navigation ensures routing runs again on every hop.
                        return await route.fulfill(status=200,body="",headers={
                            "x-swarm-redirect":destination,"content-type":"text/html"})
                if 300 <= response.status < 400:
                    return await route.abort()
                return await route.fulfill(response=response)
            finally:
                await response.dispose()

        async def route_readonly(route):
            try:
                await guard(route)
            except BrowserError:
                try:
                    await route.abort()
                except BrowserError:
                    pass

        await context.route("**/*", route_readonly)
        await context.route_web_socket("**/*", lambda socket: socket.close())
        context.on("page", lambda popup: asyncio.create_task(popup.close()))
        page.on("console", lambda m: errors.append(redact(m.text))
                if m.type == "error" and len(errors) < 24 else None)
        page.on("pageerror", lambda e: errors.append(redact(str(e))) if len(errors) < 24 else None)
        page.on("response", lambda r: network.append(dict(
            method=r.request.method, path=redact(urlsplit(r.url).path),
            status=r.status, type=r.request.resource_type)) if len(network) < 100 else None)
        yield page, network, errors
    finally:
        await context.close()


async def visit(page, url):
    target = url
    for _ in range(5):
        response = await page.goto(target, wait_until="domcontentloaded", timeout=10000)
        if not response or not allowed(url, page.url):
            raise ValueError("Navigation outside scope")
        target = response.headers.get("x-swarm-redirect")
        if not target:
            await page.wait_for_timeout(350)
            if not allowed(url,page.url):
                raise ValueError("Navigation outside scope")
            return response.status
        if not allowed(url,target):
            raise ValueError("Redirect outside scope")
    raise ValueError("Redirect limit reached")


async def capture(page, folder, name):
    path = "evidence/" + name + ".png"
    (folder / "evidence").mkdir(exist_ok=True)
    await page.screenshot(path=folder / path, animations="disabled", mask=[
        page.locator("input, textarea, [contenteditable], [data-sensitive], iframe"),
        page.get_by_text(SECRET)])
    return path


async def snapshot(page, network, errors, folder, idx, state, status):
    raw = await page.evaluate("""() => {
      const visible = el => !!el.getClientRects().length && getComputedStyle(el).visibility==='visible';
      const name = el => (el.getAttribute('aria-label') ||
        (el.getAttribute('aria-labelledby')||'').split(' ').map(id=>document.getElementById(id)?.innerText).join(' ').trim()
        || el.innerText || el.querySelector('img')?.alt || el.title || '').trim().slice(0,100);
      return {
        heading: ([...document.querySelectorAll('h1,[role=heading][aria-level="1"]')].find(visible)
          || [...document.querySelectorAll('h2,[role=heading]')].find(visible))?.innerText.slice(0,180)||'',
        snippet: document.body.innerText.trim().slice(0,600),
        controls: [...document.querySelectorAll('a[href],button,[role=tab]')].filter(visible)
          .filter(e=> !e.closest('form') && !e.download && !e.disabled).slice(0,60)
          .map(el=>({name:name(el),tag:el.tagName,url:el.href||'',active:el.getAttribute('aria-pressed')||el.getAttribute('aria-selected')}))
      }
    }""")
    controls = []
    for c in raw["controls"]:
        if c["url"] and not allowed(page.url, c["url"]):
            continue
        if c["name"] and not UNSAFE.search(c["name"]):
            controls.append({**c, "name": redact(c["name"])})
    eid = f"E{idx:02d}"
    return Evidence(id=eid, url=page.url, state=state, heading=redact(raw["heading"]),
                    snippet=redact(raw["snippet"]), controls=controls, status=status,
                    screenshot=await capture(page, folder, eid), errors=list(errors),
                    network=list(network))


def gated(page_evidence):
    return (page_evidence.status in (401, 403) or
            bool(re.search(r"access denied|sign in|log in|unauthorized|forbidden",
                           page_evidence.heading, re.I)))


def filter_control(page, name):
    return page.get_by_role("button", name=name, exact=True).or_(
        page.get_by_role("tab", name=name, exact=True)).first


async def discover(browser, settings, folder):
    queue = deque([(start_url(settings), 0, None, "")])
    seen, features, evidence, notes = set(), [], [], []

    def feature(kind, name, source, dest, action, blocked=False):
        features.append(Feature(id=f"F{len(features)+1:02d}", kind=kind, name=name,
            start=source.url, url=dest.url, action=action, heading=dest.heading,
            evidence=list(dict.fromkeys([source.id, dest.id])),
            access="blocked" if blocked else "public"))

    async def crawl():
        while queue and len(seen) < settings.pages:
            url, depth, parent, label = queue.popleft()
            if url in seen:
                continue
            seen.add(url)
            async with isolated(browser, settings) as (page, network, errors):
                try:
                    status = await visit(page, url)
                    ev = await snapshot(page, network, errors, folder, len(evidence)+1, "initial", status)
                except (ValueError, BrowserError):
                    notes.append("Navigation unavailable or redirect blocked at " + url)
                    continue
                evidence.append(ev)
                if gated(ev):
                    feature("restricted", label or "Restricted page", parent or ev, ev, "Access gate", True)
                    continue
                if status >= 400:
                    notes.append(f"HTTP {status} at {url}")
                    continue
                if parent:
                    kind = "detail" if await page.locator("time[datetime]:visible").count() else "navigation"
                    feature(kind, label, parent, ev, "Open " + label)
                elif ev.heading:
                    feature("read", ev.heading, ev, ev, "Read heading")
                for c in ev.controls:
                    if c["url"] and c["url"] not in seen and depth < settings.depth:
                        queue.append((c["url"], depth+1, ev, c["name"]))
                if any(ACTIVE.fullmatch(c["name"]) and not c["url"] for c in ev.controls):
                    name = next(c["name"] for c in ev.controls if ACTIVE.fullmatch(c["name"]) and not c["url"])
                    try:
                        control = filter_control(page, name)
                        if await control.evaluate("e => !!e.closest('form')"):
                            continue
                        await control.click()
                        await page.wait_for_timeout(200)
                        if page.url != ev.url:
                            continue
                        after = await snapshot(page, network, errors, folder, len(evidence)+1, name, status)
                        evidence.append(after)
                        feature("upcoming", name, ev, after, "Activate " + name)
                    except BrowserError:
                        notes.append("Upcoming control could not be activated")
                if not parent:
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_timeout(100)
                    evidence[-1].mobile_overflow = await page.evaluate(
                        "() => document.documentElement.scrollWidth > innerWidth + 1")
                    await capture(page, folder, evidence[-1].id+"-mobile")
        if any(x[0] not in seen for x in queue):
            notes.append("Page limit reached. Remaining links were not visited.")
    try:
        async with asyncio.timeout(settings.discovery_seconds):
            await crawl()
    except TimeoutError:
        notes.append("Discovery time limit reached")
    return features, evidence, notes
