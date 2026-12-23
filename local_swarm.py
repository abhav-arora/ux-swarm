"""Run from the fork root with uv run --no-dev local_swarm.py URL "task"."""
import os
import sys
import json
from pathlib import Path
from urllib.request import urlopen, Request

os.environ.update(LITELLM_LOCAL_MODEL_COST_MAP="True", OPENAI_API_KEY="ollama",
                  OPENAI_API_BASE="http://127.0.0.1:11434/v1",
                  OPENAI_BASE_URL="http://127.0.0.1:11434/v1")
from ux_swarm import agents, swarm, cli
from ux_swarm.users import load_users, USERS_JSON
from playwright.async_api import BrowserType

model = "gemma4:26b-a4b-it-qat"
base = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
if "://" not in base:
    base = "http://" + base
config = dict(provider="openai", api_key="ollama", model="openai/" + model)
original = agents.acompletion

async def local_completion(**kwargs):
    kwargs.update(api_base=base + "/v1", api_key="ollama", model=config["model"],
                  timeout=600)
    return await original(**kwargs)

launch = BrowserType.launch
async def chrome(self, **kwargs):
    return await launch(self, channel="chrome", **kwargs)

def main():
    os.chdir(Path(__file__).resolve().parent)
    req = Request(base + "/api/show", json.dumps({"model": model}).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=15) as result:
        if "vision" not in json.load(result).get("capabilities", []):
            sys.exit("Ollama did not report vision support for " + model)
    agents.acompletion = swarm.acompletion = local_completion
    cli.load_config = lambda: config.copy()
    cli.playwright_state = lambda: (True, Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").exists())
    BrowserType.launch = chrome
    cli.RUN_DEFAULTS.update(max_concurrent_browser=1, max_concurrent_screenshot=1)
    count = len(load_users()) if USERS_JSON.exists() else 1
    cli.cli(args=["run", "--users", str(count), "--max-steps", "3", *sys.argv[1:]])

if __name__ == "__main__":
    main()
