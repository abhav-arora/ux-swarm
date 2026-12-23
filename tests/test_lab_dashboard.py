"""Live dashboard, credential isolation and provider tests. No paid API calls."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
from unittest.mock import patch

import httpx
from playwright.async_api import async_playwright
from pydantic import BaseModel
import pytest

from lab import server
from lab.discovery import normalize_target
from lab.preferences import Preferences
from lab.provider import Denied
from lab.report import page, bundle


@pytest.fixture
def clean(tmp_path, monkeypatch):
    for name in ("OPENAI_API_KEY","ANTHROPIC_API_KEY","SWARM_PROVIDER","OLLAMA_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return lambda: Preferences(tmp_path/".swarm", tmp_path/"vault")


def test_public_urls():
    assert normalize_target(" example.org ") == "https://example.org/"
    assert normalize_target("localhost:3000/docs") == "http://localhost:3000/docs"
    url="https://example.org/search?q=coffee&page=2#results"
    assert normalize_target(url)==url
    for bad in ("","file:///data","https://user:pw@site.test/","https://site.test/?token=private",
                "https://site.test/#access_token=private","https://site.test/?action=delete"):
        with pytest.raises(ValueError):
            normalize_target(bad)
    assert "function startLab()" in page()
    assert "function startLab()" not in page({"offline":True})


def payload(prefs,p):
    return dict(target="fixture",provider=p,model=getattr(prefs.defaults,p),
                budget_usd=5.0,allow_paid=True,sessions=1,steps=3)


def test_auto_and_env(clean,tmp_path,monkeypatch):
    env=tmp_path/".env"
    env.write_text("SWARM_PROVIDER=auto\nOPENAI_API_KEY= \nANTHROPIC_API_KEY=\nOLLAMA_MODEL=qwen3:4b\n")
    prefs=clean()
    assert prefs.public()["auto"]=="ollama"
    for name in ("openai","anthropic"):
        settings,client=prefs.prepare(payload(prefs,name))
        assert (settings.provider,settings.model,settings.budget_usd)==("ollama","qwen3:4b",0)
        assert client.usage()["calls"]==0
    env.write_text("ANTHROPIC_API_KEY=dummy-claude\nOLLAMA_MODEL=gemma4:26b-a4b-it-qat\n")
    prefs=clean()
    assert prefs.public()["auto"]=="anthropic"
    assert prefs.defaults.ollama=="gemma4:26b-a4b-it-qat"
    assert prefs.secret("anthropic")=="dummy-claude"
    assert "dummy-claude" not in json.dumps(prefs.public())
    assert os.getenv("ANTHROPIC_API_KEY") is None
    monkeypatch.setenv("OPENAI_API_KEY","dummy-openai")
    assert prefs.resolve("auto")=="openai"
    monkeypatch.setenv("SWARM_PROVIDER","ollama")
    assert clean().resolve("auto")=="ollama"
    monkeypatch.setenv("SWARM_PROVIDER","anthropic")
    assert clean().resolve("auto")=="anthropic"


@pytest.mark.skipif(os.name!="nt",reason="Windows user key encryption")
def test_windows_vault(clean,tmp_path):
    pref=clean()
    key="temporary-value-to-protect"
    pref.update(dict(defaults={**pref.public()["defaults"],"provider":"openai"},api_key=key,remember=True))
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert key.encode() not in f.read_bytes()
    reopened=clean()
    assert reopened.secret("openai")==key
    assert reopened.forget({"provider":"openai"})["effective"]=="ollama"


class Decision(BaseModel):
    completed: bool


@pytest.mark.parametrize("provider",["openai","anthropic"])
def test_paid_controls(clean,provider):
    pref=clean()
    secret="temporary-test-placeholder"
    info=pref.update(dict(defaults={**pref.public()["defaults"],"provider":provider},api_key=secret))
    assert secret not in json.dumps(info) and secret not in pref.path.read_text()
    assert info["keys"][provider]=="session"
    assert clean().public()["effective"]=="ollama"
    req=payload(pref,provider)
    for invalid in [dict(allow_paid=False),dict(budget_usd=0),dict(budget_usd=.01),
                    dict(budget_usd=10),dict(model="unknown")]:
        with pytest.raises(Denied):
            pref.prepare({**req,**invalid})
    base="https://api."+provider+".com/v1"
    def fake_lookup(url,**kw):
        assert url==base+"/models/"+req["model"]
        assert secret not in url
        return httpx.Response(200,json={"id":req["model"]},request=httpx.Request("GET",url))
    with patch.object(httpx,"get",fake_lookup):
        assert pref.check({"provider":provider,"model":req["model"]})["verified"]
    _,client=pref.prepare(req)
    async def reply(_client,url,*,json,headers):
        assert json["model"]==req["model"] and secret not in str(json)
        if provider=="openai":
            assert url==base+"/chat/completions" and headers["Authorization"]=="Bearer "+secret
            body={"usage":{"prompt_tokens":100,"completion_tokens":15},
                  "choices":[{"message":{"content":'{"completed":true}'}}]}
        else:
            assert url==base+"/messages" and headers["x-api-key"]==secret
            body={"usage":{"input_tokens":100,"output_tokens":15},
                  "content":[{"type":"tool_use","name":"respond","input":{"completed":True}}]}
        return httpx.Response(200,json=body,request=httpx.Request("POST",url))
    with patch.object(httpx.AsyncClient,"post",reply):
        assert asyncio.run(client.ask("Return a decision",Decision)).completed
    assert client.usage()["spend_usd"]>0 and client.usage()["reserved_usd"]==0
    pref.forget({"provider":provider})
    assert pref.prepare(req)[0].provider=="ollama"


class Sample(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type","text/html")
        self.end_headers()
        self.wfile.write(b"<html><title>Test guide</title><h1>Project guide</h1></html>")


def test_dashboard(clean,tmp_path,monkeypatch):
    monkeypatch.setattr(server,"preferences",clean())
    monkeypatch.setattr(server,"OUTPUT",tmp_path/"reports")
    monkeypatch.setattr(server,"job",{})
    original=server.run
    async def run_with_browser(settings,**kwargs):
        settings=settings.model_copy(update={"channel":os.getenv("LAB_CHANNEL","chrome")})
        return await original(settings,**kwargs)
    monkeypatch.setattr(server,"run",run_with_browser)
    with (ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as app,
          ThreadingHTTPServer(("127.0.0.1",0),Sample) as site):
        for srv in (app,site):
            threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            asyncio.run(check_browser(app,site))
        finally:
            app.shutdown()
            site.shutdown()


async def check_browser(app,site):
    url=f"http://127.0.0.1:{app.server_port}/"
    link=f"127.0.0.1:{site.server_port}/docs"
    secret="browser-test-placeholder"
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel="chrome" if os.getenv("LAB_CHANNEL","chrome")=="chrome" else None)
        try:
            tab=await browser.new_page(viewport={"width":1366,"height":910})
            tab.set_default_timeout(15000)
            errors=[]
            tab.on("pageerror",lambda e:errors.append(str(e)))
            await tab.goto(url)
            assert await tab.locator("#website").input_value()==""
            assert "Ollama" in await tab.locator("#providerInfo").inner_text()
            assert (await tab.request.post(url+"api/settings",data={})).status==403
            await tab.locator("#website").fill(link)
            for p in ("openai","anthropic"):
                await tab.locator('header [data-do="settings"]').click()
                await tab.locator("#service").select_option(p)
                await tab.locator("#secret").fill(secret)
                await tab.locator("#saveSettings").click()
                await tab.locator("dialog").wait_for(state="hidden")
                assert await tab.locator("#website").input_value()==link
                assert await tab.locator("#runProvider").input_value()==p
                assert not await tab.locator("#consent").is_checked()
                assert await tab.locator("#go").is_disabled()
                await tab.locator("#consent").check()
                assert await tab.locator("#go").is_enabled()
                await tab.locator("#website").fill(link+"/more")
                assert await tab.locator("#go").is_disabled()
                await tab.locator("#website").fill(link)
                assert secret not in await (await tab.request.get(url+"api/settings")).text()
            await tab.locator("#runProvider").select_option("deterministic")
            await tab.locator("#sessions").fill("1")
            await tab.locator("#go").click()
            await tab.locator(".hero h1").filter(has_text="127.0.0.1").wait_for(timeout=90000)
            result=bundle(server.OUTPUT/server.job["run_id"])
            assert result["metrics"]["passes"]==1 and secret not in json.dumps(result)
            assert result["manifest"]["settings"]["target"]=="http://"+link
            await tab.reload()
            assert await tab.locator("#website").input_value()==""
            await tab.set_viewport_size({"width":390,"height":844})
            assert await tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            await tab.locator("#useDemo").click()
            assert await tab.locator("#demo").is_visible()
            await tab.locator("#menu").click()
            await tab.locator('#nav [data-do="new"]').click()
            assert await tab.locator("#website").is_visible()
            assert await tab.locator("#demo").is_hidden()
            assert errors==[]
        finally:
            await browser.close()
