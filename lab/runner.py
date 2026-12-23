"""Run orchestration and durable evidence bundles."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from playwright.async_api import async_playwright
from persona_agent import personalize, planned_candidates

from .contracts import Manifest, VERSION
from .discovery import discover, start_url
from .fixture import zone
from .ollama import LocalUnavailable, local_service
from .planning import compile_cases, index, needs, preflight, select
from .provider import Client
from .report import export
from .session import execute

ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = ROOT_DIR / "artifacts"


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def revision():
    try:
        return subprocess.check_output(["git","rev-parse","--short","HEAD"],cwd=ROOT_DIR,
                                       text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.SubprocessError):
        return "unknown"


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2,ensure_ascii=False),encoding="utf-8")
    # Readers on Windows can briefly deny replacement of an open manifest.
    for delay in (0.025, 0.05, 0.1, 0.2, 0.4, None):
        try:
            tmp.replace(path)
            break
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def dump(records):
    return [x.model_dump() for x in records]


def metrics(plan, results):
    passes = sum(r.verdict == "PASSED" for r in results)
    evaluable = sum(r.verdict in ("PASSED","FUNCTIONAL_FAILURE","USER_ABANDONED") for r in results)
    return dict(passes=passes, evaluable=evaluable, planned=len(plan.assignments),
                blocked=len(plan.blocked), failures=sum(r.verdict=="FUNCTIONAL_FAILURE" for r in results),
                false_done=sum(r.claim=="done" and r.verdict!="PASSED" for r in results))


def summary(manifest, plan, results, notes):
    m = metrics(plan, results)
    u = manifest.usage
    s = manifest.settings
    lines = ["# UX Swarm verification", "",
        f"Run `{manifest.run_id}` • {s.provider} • {s.model} • {s.target}", "",
        f"**{m['passes']}/{m['planned']}** planned assignments passed. "
        f"**{m['passes']}/{m['evaluable']}** evaluable attempts passed.",
        "Evaluable attempts include passes, reproduced failures and user abandonment. "
        "A zero denominator means no evaluable data.",
        f"Planned case coverage is {plan.overall}, including {len(plan.blocked)} blocked. "
        f"Critical coverage is {plan.critical}. Targets {'met' if plan.target_met else 'missed'}.",
        f"Unverified completion claims total {m['false_done']}.",
        f"Model spend is USD {u['spend_usd']:.6f} with USD {u['reserved_usd']:.6f} in unresolved reservations.",
        f"Model calls total {u['calls']} with {u['input_tokens']} input and {u['output_tokens']} output tokens.",
        "", "## Assignment outcomes", ""]
    for r in results:
        detail = f" • {r.reason}" if r.reason else ""
        lines.append(f"- **{r.assignment_id}** • {r.verdict} • attempt {r.attempt} • {r.seconds}s{detail}")
        lines.append("  - Checks " + (", ".join(f"{k} {'passed' if v else 'failed'}"
                                                  for k,v in r.checks.items()) or "unavailable"))
        if r.evidence:
            lines.append(f"  - [Final evidence]({r.evidence[-1]})")
        for item in r.friction:
            lines.append("  - Friction " + item)
        if r.replay.get("steps"):
            lines.append("  - Reproduce by following " + " → ".join(r.replay["steps"]))
    lines += ["","## Coverage gaps and limitations",""]+["- "+n for n in plan.gaps+notes]
    lines += ["- Synthetic observations cannot establish human success rates.",
              "- Keyboard-only sessions do not test actual screen readers.",
              "- Discovery is limited to public same-origin pages, links and supported event controls. "
              "No API contract was supplied. Unobserved routes remain untested.",
              "- An unexpected date must recur in a clean browser context to be attributed to the website."]
    if s.provider == "deterministic":
        lines.append("- Scripted choices test orchestration and verification only.")
    return "\n".join(lines)+"\n"


async def run(settings, root=OUTPUT, on_progress=None, browser=None, client=None):
    start_url(settings)
    zone(settings.timezone)
    if settings.provider == "deterministic":
        settings = settings.model_copy(update={"model":"scripted-v1"})
    client = client or Client(settings)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:6]
    folder = root/run_id
    folder.mkdir(parents=True,exist_ok=False)
    m = Manifest(run_id=run_id,revision=revision(),settings=settings,started=timestamp())
    def update(phase):
        m.phase, m.usage = phase,client.usage()
        write(folder/"manifest.json",m.model_dump())
        if on_progress:
            on_progress(run_id, phase)

    async def pipeline(browser):
        update("Discovering")
        features, evidence, notes = await discover(browser,settings,folder)
        write(folder/"capabilities.json",dict(version=VERSION, features=dump(features),
                                              evidence=dump(evidence),notes=notes.copy()))
        if not features:
            raise ValueError("No accessible workflows discovered. Check URL and scope.")
        update("Planning")
        cases = compile_cases(features,evidence,settings)
        write(folder/"cases.json",dict(version=VERSION,cases=dump(cases)))
        update("Selecting personas")
        candidates = planned_candidates(cases,needs(cases))
        people, plan = select(cases,candidates,settings)
        people = await personalize(people,cases,client,notes)
        preflight(settings,features,evidence,cases,people,plan,folder)
        write(folder/"personas.json",dict(version=VERSION,personas=dump(people)))
        write(folder/"plan.json",plan.model_dump())
        by_case, by_person = index(cases), index(people)
        results = []
        with (folder/"results.jsonl").open("x",encoding="utf-8") as stream:
            for i,a in enumerate(plan.assignments,1):
                update(f"Running {i} of {len(plan.assignments)}")
                result = await execute(browser,settings,features,by_case[a.case_id],by_person[a.persona_id],
                                       a,client,folder)
                results.append(result)
                stream.write(result.model_dump_json()+"\n")
                stream.flush()
        update("Reporting")
        m.finished = timestamp()
        (folder/"summary.md").write_text(summary(m,plan,results,notes),encoding="utf-8")
        write(folder/"metrics.json",dict(version=VERSION,**metrics(plan,results),notes=notes))
        export(folder, m.model_copy(update={"phase":"Complete"}))
        update("Complete")
        return folder
    update("Checking Ollama" if settings.provider == "ollama" else "Starting Chrome")
    try:
        async with local_service(settings):
            if browser:
                return await pipeline(browser)
            async with async_playwright() as pw:
                b = await pw.chromium.launch(channel="chrome" if settings.channel=="chrome" else None)
                try:
                    return await pipeline(b)
                finally:
                    await b.close()
    except Exception as exc:
        m.finished = timestamp()
        m.notice = ("No accessible workflows discovered. Check the URL, network and scope."
                    if str(exc).startswith("No accessible") else type(exc).__name__+" during "+m.phase)
        if isinstance(exc, LocalUnavailable):
            m.notice = str(exc)
        if isinstance(exc, PermissionError) and exc.filename:
            m.notice += " (" + Path(exc.filename).name + ")"
        update("Error")
        raise
