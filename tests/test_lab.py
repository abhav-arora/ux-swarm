import asyncio
import json
from unittest.mock import AsyncMock, Mock
import pytest
from pydantic import ValidationError
from lab.contracts import Case, Evidence, Feature, Settings
from lab.discovery import allowed, redact
from lab.planning import compile_cases, needs, preflight, select, validate_cases
from lab.provider import Client, Denied
from lab.fixture import ROOT
from persona_agent import planned_candidates
from lab.session import Action, check_action, record_friction
from lab.contracts import Result
from lab.verify import future
from lab.provider import InvalidReply
from lab import ollama
from datetime import datetime, timezone


def test_local_server_ownership(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key-for-child-test")
    child = Mock(returncode=None, wait=AsyncMock())
    spawn = AsyncMock(return_value=child)
    monkeypatch.setattr(ollama.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(ollama.shutil, "which", lambda name: "ollama")
    monkeypatch.setattr(ollama, "installed", AsyncMock(side_effect=[
        {"qwen3:4b"}, None, {"qwen3:4b"}
    ]))

    async def exercise():
        for provider in ("deterministic", "openai", "anthropic", "ollama"):
            async with ollama.local_service(Settings(provider=provider, model="qwen3:4b")):
                spawn.assert_not_awaited()
        with pytest.raises(RuntimeError, match="cancel test"):
            async with ollama.local_service(Settings(model="qwen3:4b")):
                spawn.assert_awaited_once()
                env = spawn.await_args.kwargs["env"]
                assert env["OLLAMA_HOST"] == "http://127.0.0.1:11434"
                assert env["OLLAMA_NO_CLOUD"] == "1" and "OPENAI_API_KEY" not in env
                raise RuntimeError("cancel test")
        child.terminate.assert_called_once()
        child.wait.assert_awaited_once()
    asyncio.run(exercise())


def test_ollama_configuration_never_starts_remote_or_downloads(monkeypatch):
    spawn = AsyncMock()
    monkeypatch.setattr(ollama.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(ollama, "installed", AsyncMock(side_effect=[None, {"other:latest"}]))

    async def exercise():
        for host in ("https://outside.invalid", "http://user@localhost:1234", "localhost:1234", "[::1]:1234"):
            monkeypatch.setenv("OLLAMA_HOST", host)
            with pytest.raises(ollama.LocalUnavailable):
                async with ollama.local_service(Settings(model="qwen3:4b")):
                    pytest.fail("Model unavailable")
        spawn.assert_not_awaited()
    asyncio.run(exercise())


def test_empty_model_notes_are_not_friction():
    result = Result(assignment_id="A01", attempt=1)
    for note in ("", "None.", "empty", "N/A", "No friction", "Empty list after filtering"):
        record_friction(result, note)
    assert result.friction == ["Empty list after filtering"]


def test_keyboard_and_loop_policy():
    with pytest.raises(Denied):
        check_action(Action(action="click", index=0),True,1,{},"same")
    with pytest.raises(Denied):
        check_action(Action(action="click", index=4),False,1,{},"same")
    repeats = {}
    with pytest.raises(InvalidReply):
        for _ in range(3):
            check_action(Action(action="press_key",key="Tab"),True,1,repeats,"same")


def test_future_nonempty_title_and_local_day():
    now = datetime(2026,12,23,tzinfo=timezone.utc)
    valid = dict(date="2026-12-24", title="Class", label="24 Dec")
    assert future([valid],now)
    assert not future([],now)
    for bad in [dict(title=""),dict(date=""),dict(label=""),dict(date="2026-12-24T00:01:00+05:30")]:
        assert not future([valid,{**valid,**bad}],now)


def inventory(folder, kinds=("upcoming", "detail", "restricted")):
    (folder / "evidence").mkdir(exist_ok=True)
    (folder / "evidence" / "E01.png").touch()
    evidence = [Evidence(id="E01", url=ROOT, state="observed", heading="Events",
        status=200, snippet="Events", controls=[], screenshot="evidence/E01.png",
        network=[], errors=[])]
    features = [Feature(id=f"F{i:02d}", kind=k, name=k, start=ROOT, url=ROOT,
        action="Open", evidence=["E01"], heading="Events",
        access="blocked" if k == "restricted" else "public") for i,k in enumerate(kinds,1)]
    return features, evidence, compile_cases(features, evidence, Settings())


def test_cannot_invent_flow(tmp_path):
    f, e, c = inventory(tmp_path)
    bad = c[0].model_copy(update=dict(feature_ids=["F99"], goal="Checkout"))
    with pytest.raises(ValueError):
        validate_cases([bad]+c[1:], f, e, Settings())
    with pytest.raises(ValidationError):
        Case.model_validate({**c[0].model_dump(), "checks":["eval"]})
    with pytest.raises(ValueError):
        compile_cases(f, [], Settings())


def test_selection_and_gaps(tmp_path):
    _, _, c = inventory(tmp_path)
    candidates = planned_candidates(c, needs(c))
    duplicate = candidates[0].model_copy(update=dict(id="P98",label="Alternative"))
    people, plan = select(c, [duplicate]+candidates, Settings())
    assert len(people) == 3 and duplicate not in people
    assert plan.critical == "1/1" and plan.overall == "2/3" and plan.blocked == ["TC03"]
    assert not plan.target_met and len(plan.gaps) == 1
    assert {p.behavior for p in people} == {"keyboard", "pointer"}
    assert len(planned_candidates(c[:1], needs(c[:1]))) == 2
    assert not planned_candidates(c, set())
    assert any("budget" in g for g in select(c, candidates, Settings(sessions=1))[1].gaps)
    with pytest.raises(ValueError):
        select(c, [duplicate.model_copy(update=dict(eligible=["TC03"]))], Settings())
    with pytest.raises(ValueError):
        select(c, [duplicate.model_copy(update=dict(role="admin"))], Settings())


def test_preflight(tmp_path):
    f, e, c = inventory(tmp_path)
    people, plan = select(c, planned_candidates(c, needs(c)), Settings())
    preflight(Settings(), f, e, c, people, plan, tmp_path)
    for update in [dict(steps=25), dict(device="mobile"), dict(case_id="TC03"),
                   dict(persona_id="missing"), dict(retries=3)]:
        bad = plan.model_copy(deep=True)
        bad.assignments[0] = bad.assignments[0].model_copy(update=update)
        with pytest.raises(ValueError):
            preflight(Settings(), f, e, c, people, bad, tmp_path)


def test_navigation_groups_follow_distinct_intents(tmp_path):
    labels = ["Help","FAQ","Pricing","Guide","News","Schedule","Jobs","Privacy","About","Products","Gallery"]
    features, evidence, _ = inventory(tmp_path,["navigation"]*len(labels))
    for f, name in zip(features,labels):
        f.name = name
    cases = compile_cases(features,evidence,Settings())
    people = planned_candidates(cases,needs(cases))
    assert len(people)==10 and people[0].eligible==["TC01","TC02"]
    assert len(select(cases,people,Settings(sessions=3))[1].assignments)==3


def test_scope_and_redaction():
    assert allowed(ROOT, ROOT+"news")
    for bad in ["https://events.test.evil/", "https://evil@events.test/", "http://events.test/",
                ROOT+"%64elete", ROOT+"?token=secret", "javascript:alert(1)", ROOT+"logout"]:
        assert not allowed(ROOT, bad)
    assert "sensitive" not in redact("token=sensitive")


@pytest.mark.parametrize("provider", ["openai","anthropic"])
def test_budget(provider,monkeypatch):
    client = Client(Settings(provider=provider, model="test",budget_usd=0.0015))
    monkeypatch.delenv("SWARM_PRICES", raising=False)
    with pytest.raises(Denied):
        client.reserve(100)
    monkeypatch.setenv("SWARM_PRICES", json.dumps({provider+"/test":
        {"context":1000,"input_per_m":1,"output_per_m":2}}))
    client.reserve(100)
    with pytest.raises(Denied):
        client.reserve(100)
    assert client.usage()["unsettled"] == 1
