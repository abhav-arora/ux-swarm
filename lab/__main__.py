"""Command line entry point. Local-only by default."""
import argparse
import asyncio
import sys
from .contracts import Settings
from .discovery import normalize_target
from .preferences import Preferences
from .provider import PRESETS, Client


def main():
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run a controlled UX Swarm test")
    parser.add_argument("target", nargs="?",default="fixture",help="fixture, broken or a public read-only URL")
    parser.add_argument("--provider", choices=["auto","ollama","deterministic","openai","anthropic"],default="auto")
    parser.add_argument("--model")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--budget-usd",type=float,default=0)
    parser.add_argument("--sessions",type=int,default=16)
    parser.add_argument("--steps",type=int,default=15)
    parser.add_argument("--retries",type=int,default=2)
    parser.add_argument("--channel",choices=["chrome","chromium"],default="chrome")
    parser.add_argument("--timezone",default="Asia/Kolkata")
    parser.add_argument("--serve",action="store_true")
    parser.add_argument("--open",action="store_true",help="Open the dashboard in Chrome")
    parser.add_argument("--port",type=int,default=8721)
    args = parser.parse_args()
    if args.serve:
        from .server import serve
        return serve(args.port, args.open)
    from .runner import OUTPUT, run
    prefs = Preferences(OUTPUT.parent / ".swarm")
    provider = prefs.resolve(args.provider)
    if provider in PRESETS and not args.allow_paid:
        if args.provider != "auto":
            parser.error("Cloud execution requires --allow-paid and --budget-usd")
        provider = "ollama"
    if provider in PRESETS and not 0 < args.budget_usd <= prefs.defaults.budget_usd:
        parser.error("Choose a positive --budget-usd within the configured maximum")
    if args.provider in PRESETS and provider == "ollama":
        print("Missing API key. Falling back to local Ollama.")
    model = getattr(prefs.defaults,provider,"scripted-v1")
    if args.model and (args.provider == provider or (args.provider == "auto" and provider in PRESETS)):
        model = args.model
    if provider in PRESETS and model not in PRESETS[provider]:
        parser.error("Choose a supported model from Settings")
    try:
        target = normalize_target(args.target)
    except ValueError:
        parser.error("Enter a public HTTP(S) URL without credentials or sensitive parameters")
    settings = Settings(target=target, provider=provider, model=model,
        sessions=args.sessions, steps=args.steps, retries=args.retries, channel=args.channel,
        budget_usd=args.budget_usd if provider in PRESETS else 0,timezone=args.timezone)
    client = Client(settings)
    if provider in PRESETS:
        client = Client(settings,api_key=prefs.secret(provider),price=PRESETS[provider][model])
        client.reserve(512,dry_run=True)
    print(f"Using {provider} / {model}",flush=True)
    folder = asyncio.run(run(settings,client=client,on_progress=lambda i,p:print(i,p,flush=True)))
    print(folder)
    print((folder/"summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
