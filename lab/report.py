"""Self-contained interactive reports. Bundle only known, sanitized run files."""
import base64
import json
from pathlib import Path
import re

WEB = Path(__file__).parent / "web"
ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
IMAGE = re.compile(r"evidence/[AE][\d-]+(?:mobile|final|replay)?\.png")


def read(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def history(root):
    items = []
    for path in sorted(root.glob("*/manifest.json"),reverse=True):
        if not ID.fullmatch(path.parent.name):
            continue
        try:
            item = read(path.parent,"manifest.json")
            if (path.parent/"metrics.json").exists():
                item["metrics"] = read(path.parent,"metrics.json")
            items.append(item)
        except (OSError, ValueError):
            continue
    return items


def bundle(folder, images=False):
    data = {name: read(folder, name+".json") for name in
            ("manifest","plan","capabilities","personas","cases","metrics")}
    data["results"] = [json.loads(line) for line in (folder/"results.jsonl").read_text(
        encoding="utf-8").splitlines()]
    data["summary"] = (folder/"summary.md").read_text(encoding="utf-8")
    if images:
        data["images"] = {"evidence/"+path.name: "data:image/png;base64," +
                          base64.b64encode(path.read_bytes()).decode()
                          for path in (folder/"evidence").glob("*.png")
                          if IMAGE.fullmatch("evidence/"+path.name) and not path.is_symlink()}
    return data


def page(data=None):
    raw = json.dumps(data,ensure_ascii=True).replace("<",r"\u003c")
    template = (WEB/"index.html").read_text(encoding="utf-8")
    styles = (WEB/"style.css").read_text(encoding="utf-8")
    script = (WEB/"app.js").read_text(encoding="utf-8")
    if data is None:
        styles += "\n"+(WEB/"controls.css").read_text(encoding="utf-8")
        script = (WEB/"controls.js").read_text(encoding="utf-8")+"\n"+script
    return (template.replace("/*STYLES*/",styles)
            .replace("/*SCRIPT*/",script)
            .replace("/*BUNDLE*/",raw))


def export(folder, manifest=None):
    data = bundle(folder,True)
    if manifest:
        data["manifest"] = manifest.model_dump()
    report = page(data)
    (folder/"report.html").write_text(report,encoding="utf-8")


def comparison_report(folders, destination):
    """Build a portable gallery of completed runs without a web server."""
    data = [bundle(folder,images=True) for folder in folders]
    if not data or any(d["manifest"]["phase"]!="Complete" for d in data):
        raise ValueError("Only completed runs can be exported")
    with destination.open("x",encoding="utf-8") as output:
        output.write(page(data))
