"""Compile bounded, declarative checks from observed UI. No page-supplied code."""
from .contracts import Assignment, Case, Plan
from .discovery import allowed, start_url


def index(records):
    items = {item.id: item for item in records}
    if len(items) != len(records) or any(not k for k in items):
        raise ValueError("Empty or duplicate ID")
    return items


def case_for(f, steps):
    blocked = f.access == "blocked"
    if blocked:
        goal, checks = f"View the restricted {f.name} area", ["gate"]
    elif f.kind == "upcoming":
        goal = "Use the event filter to display a list of only upcoming events with readable dates."
        checks = ["filter_active", "future_list"]
    elif f.kind == "read":
        goal, checks = "Identify the main heading on this page.", ["heading"]
    else:
        goal = f"Open the details for {f.name}." if f.kind == "detail" else f"Open {f.name}."
        checks = ["destination"]
        if f.heading:
            checks.append("heading")
        if f.kind == "detail":
            checks.append("readable")
    return Case(id="TC"+f.id[1:], feature_ids=[f.id], goal=goal,
                preconditions=["Authorized staff credentials"] if blocked else ["Public access"],
                priority=3 if f.kind == "upcoming" else 1 if f.kind == "read" else 2,
                steps=steps, checks=checks, blocked=blocked,
                behaviors=["pointer", "keyboard"] if f.kind == "upcoming" else ["pointer"],
                basis="inferred from label" if f.kind == "upcoming" else "observed")


def compile_cases(features, evidence, settings):
    refs = index(evidence)
    index(features)
    cases = []
    for f in features:
        if any(k not in refs for k in f.evidence):
            raise ValueError("Missing evidence")
        if (refs[f.evidence[0]].url != f.start or refs[f.evidence[-1]].url != f.url
                or not all(allowed(start_url(settings), url) for url in (f.url, f.start))
                or f.heading != refs[f.evidence[-1]].heading):
            raise ValueError("Evidence mismatch")
        cases.append(case_for(f, settings.steps))
    return cases


def validate_cases(cases, features, evidence, settings):
    canonical = index(compile_cases(features, evidence, settings))
    if index(cases) != canonical:
        raise ValueError("Unobserved feature or inconsistent goal, priority, access or checks")


def needs(cases):
    return {(c.id, b) for c in cases if not c.blocked for b in c.behaviors}


def validate_candidate(persona, cases):
    by_id = index(cases)
    if persona.role != "visitor" or not persona.eligible or any(
        k not in by_id or by_id[k].blocked or persona.behavior not in by_id[k].behaviors
        for k in persona.eligible
    ):
        raise ValueError("Persona is ineligible for assigned role, behavior or case")


def select(cases, candidates, settings):
    """Greedy marginal weighted coverage per session unit. Ties use ID order."""
    by_id = index(cases)
    pending = needs(cases)
    selected, assignments = [], []
    pool = {}
    for p in index(candidates).values():
        validate_candidate(p, cases)
        key = p.behavior, p.expertise, p.strategy, tuple(sorted(set(p.eligible)))
        if key not in pool or (p.cost, p.id) < (pool[key].cost, pool[key].id):
            pool[key] = p
    while pending and len(assignments) < settings.sessions:
        choices = []
        for p in pool.values():
            gain = sorted((cid for cid, mode in pending if mode == p.behavior and cid in p.eligible),
                          key=lambda k: (-by_id[k].priority, k))[:settings.sessions-len(assignments)]
            if gain:
                score = sum(by_id[k].priority for k in gain) / (len(gain)*p.cost)
                choices.append((-score, -len(gain), p.id, gain, p))
        if not choices:
            break
        _, _, _, gain, p = min(choices)
        selected.append(p)
        for cid in gain:
            pending.remove((cid, p.behavior))
            assignments.append(Assignment(id=f"A{len(assignments)+1:02d}", persona_id=p.id,
                case_id=cid, steps=by_id[cid].steps, retries=settings.retries, seconds=settings.session_seconds))
    blocked = [c.id for c in cases if c.blocked]
    covered = {c.id for c in cases if not c.blocked and all((c.id,m) not in pending for m in c.behaviors)}
    critical = {c.id for c in cases if c.priority == 3}
    reason = "session budget exhausted" if len(assignments) >= settings.sessions else "no eligible persona"
    gaps = [f"{k} · {m} · {reason}" for k,m in sorted(pending)]
    gaps.extend(f"{k} · blocked · staff credentials unavailable" for k in blocked)
    plan = Plan(assignments=assignments, gaps=gaps, overall=f"{len(covered)}/{len(cases)}",
                critical=f"{len(covered & critical)}/{len(critical)}",
                target_met=bool(cases) and critical <= covered and len(covered) >= .9*len(cases),
                blocked=blocked)
    return selected, plan


def preflight(settings, features, evidence, cases, people, plan, folder):
    validate_cases(cases, features, evidence, settings)
    by_id, users = index(cases), index(people)
    for ev in evidence:
        path = (folder / ev.screenshot).resolve()
        if not path.is_relative_to((folder / "evidence").resolve()) or not path.is_file():
            raise ValueError("Missing or invalid evidence image")
    index(plan.assignments)
    pairs = set()
    for a in plan.assignments:
        if a.persona_id not in users or a.case_id not in by_id:
            raise ValueError("Unknown assignment reference")
        p, c = users[a.persona_id], by_id[a.case_id]
        validate_candidate(p, cases)
        if (a.device != "desktop" or a.case_id not in p.eligible or c.blocked
                or a.steps > c.steps or a.seconds > settings.session_seconds
                or a.retries > settings.retries or (a.case_id, p.behavior) in pairs):
            raise ValueError("Forbidden assignment or limit")
        pairs.add((a.case_id, p.behavior))
    if len(pairs) > settings.sessions:
        raise ValueError("Session limit exceeded")
