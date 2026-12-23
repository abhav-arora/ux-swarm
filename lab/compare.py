"""Compare verified outcomes on matched workflows, without any new model calls."""
import argparse
import json
from .report import ID, bundle
from .runner import OUTPUT


def signature(data):
    users = {p["id"]:p for p in data["personas"]["personas"]}
    settings = data["manifest"]["settings"]
    return (settings["target"], settings["timezone"], settings["channel"],
            data["cases"]["cases"], [(a["id"],a["case_id"],a["device"],a["steps"],
            a["retries"],a["seconds"],users[a["persona_id"]]["behavior"],
            users[a["persona_id"]]["strategy"]) for a in data["plan"]["assignments"]])


def compare(runs):
    if len(runs)<2 or any(signature(r)!=signature(runs[0]) for r in runs[1:]):
        raise ValueError("Use matching targets, cases, behavior assignments and limits")
    rows = []
    for run in runs:
        m, counts = run["manifest"],run["metrics"]
        results = run["results"]
        rows.append(dict(run=m["run_id"], provider=m["settings"]["provider"],
            model=m["settings"]["model"],verified=counts["passes"],planned=counts["planned"],
            evaluable=counts["evaluable"],false_completions=counts["false_done"],
            infrastructure_errors=sum(r["verdict"]=="INFRASTRUCTURE_ERROR" for r in results),
            mean_session_seconds=round(sum(r["seconds"] for r in results)/len(results),2) if results else None,
            spend_usd=m["usage"]["spend_usd"],reserved_usd=m["usage"]["reserved_usd"]))
    return rows


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs",nargs="+")
    args=parser.parse_args()
    if any(not ID.fullmatch(name) for name in args.runs):
        parser.error("Expected local run IDs")
    print(json.dumps(compare([bundle(OUTPUT/name) for name in args.runs]),indent=2))
