"""Chrome regression suite. No paid services or outbound site requests."""
import asyncio
import os

from playwright.async_api import async_playwright

from lab.contracts import Settings
from lab.discovery import discover, isolated, visit
from lab.fixture import ROOT
from lab.planning import compile_cases, select, needs
from lab.provider import Client, Outage
from lab.report import bundle
from lab.runner import run
from lab.session import execute
from persona_agent import planned_candidates


class FakeClient(Client):
    def __init__(self, settings, outage=False):
        super().__init__(settings)
        self.outage = outage

    async def ask(self, prompt, record, limit):
        self.calls += 1
        if self.outage:
            raise Outage("offline")
        assert "aria-pressed" not in prompt and "future_list" not in prompt
        if "choice" in record.model_fields:
            return record(choice="Done",friction="")
        if "heading" in record.model_fields:
            return record(heading=self.heading, friction="Heading was difficult to scan.")
        return record(completed=True, friction="Heading was difficult to scan.")


def test_real_browser_workflows(tmp_path):
    asyncio.run(workflows(tmp_path))


async def workflows(folder):
    channel = os.environ.get("LAB_CHANNEL","chrome")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel=channel if channel=="chrome" else None)
        try:
            for target in ("fixture","broken"):
                settings = Settings(target=target,provider="deterministic",channel=channel)
                path = await run(settings,root=folder,browser=browser)
                data = bundle(path)
                results = data["results"]
                assert len(data["capabilities"]["evidence"]) == 6
                assert len(data["personas"]["personas"]) == 4
                assert data["plan"]["blocked"] == ["TC06"]
                assert data["plan"]["overall"] == "5/6"
                assert data["metrics"]["passes"] == (6 if target == "fixture" else 4)
                assert data["metrics"]["false_done"] == (0 if target == "fixture" else 2)
                assert data["manifest"]["usage"]["calls"] == 0
                assert len(results) == len(set(r["assignment_id"] for r in results)) == 6
                assert all((path / img).exists() for r in results for img in r["evidence"])
                keys = results[2]["actions"]
                assert [k["description"] for k in keys] == ["press_key Tab","press_key Enter","done"]
                assert keys[1]["focus"] == "Upcoming"
                if target == "broken":
                    for r in (results[0], results[2]):
                        assert r["verdict"] == "FUNCTIONAL_FAILURE"
                        assert r["replay"]["confirmed"] and not r["checks"]["future_list"]
                assert all(ev["url"].startswith(ROOT) for ev in data["capabilities"]["evidence"])
                assert not any(ev["mobile_overflow"] for ev in data["capabilities"]["evidence"])

            # Test the actual self-contained report in Chrome with no server.
            report = await browser.new_page()
            errors = []
            report.on("pageerror",lambda e:errors.append(str(e)))
            await report.goto((path/"report.html").as_uri())
            await report.get_by_role("button", name="Needs review").click()
            assert await report.locator("tbody tr").count() == 2
            await report.locator("tbody tr").first.click()
            assert await report.locator("#frame").evaluate("img => img.complete && !!img.naturalWidth")
            await report.get_by_role("button",name="Close",exact=True).click()
            await report.locator('[data-id="people"]').first.click()
            assert await report.locator(".person").count() == 4
            await report.locator('[data-id="images"]').first.click()
            await report.locator(".shot").first.click()
            assert await report.locator("dialog img").first.evaluate("img => img.complete && !!img.naturalWidth")
            await report.keyboard.press("Escape")
            await report.set_viewport_size({"width":390,"height":844})
            assert await report.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors
            await report.close()

            local = Settings(channel=channel)
            async with isolated(browser,local) as (first,_,_):
                await visit(first, ROOT)
                await first.evaluate("document.cookie='only_here=yes'; localStorage.setItem('test','yes')")
                assert await first.evaluate("document.cookie=='only_here=yes'")
                # Form submissions, off-origin popups and off-origin fetches cannot access a network.
                for expression in ["fetch('https://outside.invalid/')", "fetch('/create',{method:'POST'})"]:
                    assert await first.evaluate(expression+".then(()=>false).catch(()=>true)")
                await first.get_by_text("External").click()
                await first.wait_for_timeout(200)
                assert len(first.context.pages)==1
            async with isolated(browser,local) as (second,_,_):
                await visit(second,ROOT)
                assert await second.evaluate("!document.cookie && !localStorage.getItem('test')")

            features, evidence, _ = await discover(browser,local,folder)
            cases = compile_cases(features,evidence,local)
            people, plan = select(cases,planned_candidates(cases,needs(cases)),local)
            async def simulate(idx, offline=False, heading="Campus events"):
                a = plan.assignments[idx]
                c = next(c for c in cases if c.id==a.case_id)
                p = next(p for p in people if p.id==a.persona_id)
                client = FakeClient(local,offline)
                client.heading = heading
                return await execute(browser,local,features,c,p,a,client,folder)
            false_claim = await simulate(0)
            assert false_claim.claim=="done" and false_claim.verdict=="INCONCLUSIVE"
            assert not false_claim.replay["confirmed"]
            passed = await simulate(1)
            assert passed.verdict=="PASSED" and passed.friction
            wrong = await simulate(1, heading="An invented title")
            assert wrong.verdict=="INCONCLUSIVE" and wrong.claim=="done"
            assert wrong.checks["heading"] and not wrong.checks["answer_matches"]
            outage = await simulate(1,True)
            assert outage.verdict=="INFRASTRUCTURE_ERROR" and outage.attempt==3
            assert {prev["assignment_id"] for prev in outage.previous_attempts}=={outage.assignment_id}
        finally:
            await browser.close()
