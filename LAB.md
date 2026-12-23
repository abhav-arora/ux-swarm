# UX Swarm Lab

The dashboard starts from the repository root. Run **Start-Lab.cmd** on Windows and keep the terminal open. Stop it with Ctrl+C. The dashboard listens on [127.0.0.1:8721](http://127.0.0.1:8721/) and opens Chrome. A saved **report.html** opens directly in a browser and needs no running server.

## Run a first test

1. Paste the URL of a public website you have permission to test. A domain without a scheme uses HTTPS. Local addresses such as `localhost:3000/docs` default to HTTP. Use the final URL when possible. Do not include credentials, tokens or private links.
2. Review the provider and session limits. **Start run** tests the pasted URL. **Try a demo** selects a working or deliberately broken events filter. Scripted mode exercises Playwright without an AI model.
3. Review **Test cases**, **Personas**, **Evidence** and the session results. Open **Needs review** to compare steps, the final screen and independent replay. A fresh launch starts with an empty URL. Earlier tests remain under **Run history**.

## Provider settings

Start-Lab.cmd creates `.env` from `.env.example` only when missing. On other platforms copy the template to `.env` yourself. Restart the server after editing it. Keep the real file private. The dashboard never sends stored keys back to the browser. A OneDrive folder may sync the local file and run history.

- **Auto** uses `SWARM_PROVIDER`. With `auto`, an OpenAI key takes priority, followed by an Anthropic key and then Ollama. Use `SWARM_PROVIDER=anthropic` to prefer Claude when both keys exist. Select Auto again to follow this preference after saving a specific provider in Settings.
- **Ollama** uses an installed local model. The initial value of `OLLAMA_MODEL` is `qwen3:4b`. After saving Settings, change the model there. Check installed models with `ollama list`. Use `ollama pull qwen3:4b` if needed. The tester uses visible text and controls, so a vision model is optional. The separate legacy screenshot launcher uses Gemma.
- **OpenAI** uses `OPENAI_API_KEY`. **Claude** uses `ANTHROPIC_API_KEY`. A missing selected key uses the local model. An invalid credential, outage or exhausted budget is reported without sending the task to a different provider. Select a provider in Settings to change its model. Test key checks model metadata without generation. This does not verify remaining credits or generation access.
- A session key overrides a Windows-encrypted key, then the process environment and finally the project file. Session keys disappear when the server exits. Windows persistence uses current-user DPAPI under `%LOCALAPPDATA%\UXSwarmLab`. Removing a stored key leaves environment variables and the project file alone.
- Paid sessions require per-run consent. Page text, URLs, persona data, actions and tasks go to the selected provider. The local budget starts at USD 5 per run. Each request reserves the full configured input context plus the maximum output. The client reconciles usage from returned token counts and holds unresolved reservations. These are local estimates. Check the rates in `lab/provider.py` before benchmarking.

The dashboard runs one job at a time. If Ollama is installed but stopped, the Lab starts a local server on demand and stops its own process after the test. It leaves an existing service running. Setting `OLLAMA_HOST` in the shell selects an existing loopback service and disables automatic startup. No models are downloaded during a run. Use `Start-Lab.cmd --no-open` to start just the server.

## Reproduce with PowerShell

Use Python 3.11, uv and Google Chrome. A fresh checkout needs the initial dependency sync. Run the commands below from the repository root.

```powershell
uv sync --frozen
$env:LITELLM_LOCAL_MODEL_COST_MAP = "True"
$py = ".\.venv\Scripts\python.exe"
& $py -m lab --serve --open
```

For an individual run, use one of these commands instead of the server command.

```powershell
& $py -m lab fixture --provider deterministic --steps 6 --retries 0
& $py -m lab broken --provider deterministic --steps 6 --retries 0
& $py -m lab fixture --provider ollama --model qwen3:4b --steps 6 --retries 0
& $py -B -m pytest -q tests test_persona_agent.py --disable-warnings --tb=short
```

Without paid authorization, the Lab CLI defaults to Chrome, local Ollama, the configured model, 15 steps, two infrastructure retries, one active session and at most 16 assignments. Bound the run with `--sessions`, `--steps`, `--retries` and `--timezone`. Use `--channel chromium` with a Playwright Chromium install. Predefined users and manual generation via `persona_agent.py` remain separate. Planned runs never modify `.swarm/users.json`.

## How the report works

Discovery is bounded to eight pages, depth two and 45 seconds by default. It captures visible controls, a text excerpt, screenshots, browser errors and response metadata. The case compiler uses headings, same-origin navigation, dated detail pages, recognized Upcoming buttons or tabs and access gates. Planned roles are public visitors. The selector groups equivalent behaviors and ranks marginal coverage by case priority and cost. It only sends selected profiles to the model for individual constraints and abandonment criteria. The number of profiles follows the supported tasks.

Sessions reuse UX Swarm's element extraction and step prompt. Every assignment starts in a new context. The agent receives its goal, profile and visible controls. For reading tasks, the agent quotes the heading it saw. A separate verifier compares the answer with the observed heading and checks the final DOM and URL. If the Upcoming filter leaves an old event visible, a clean session has to reproduce the defect. Ambiguous cases stay inconclusive. A result with friction can still pass.

The **verified pass rate** uses every planned assignment. The evaluable denominator contains passes, reproduced failures and user abandonment. **Case coverage** requires all planned behaviors for a case. Blocked and omitted cases stay in the overall denominator. Targets are 100% critical and 90% overall. Multiple failed sessions can describe a single defect.

Each `artifacts/<run_id>/` contains the manifest, capabilities, cases, personas, plan, result JSON Lines, summary, metrics, screenshots and interactive report. The dashboard provides offline HTML, Markdown and JSON exports. Compare two matching runs with `python -m lab.compare RUN_ID_1 RUN_ID_2`. Different models can describe the same role differently. This tool checks targets, cases, behaviors and limits before comparing outcomes.

## Scope and costs

- Exercise authorized public test pages. The browser blocks forms through its action policy, non-read requests, off-origin traffic and redirects, WebSockets, popups, sensitive query parameters and many state-changing paths. A poorly designed server can mutate data on GET. Use a test environment for sensitive applications.
- The read-only policy can suppress features, cross-origin assets and redirects. Coverage is limited to supported UI patterns. A mobile overflow check and keyboard input cannot certify accessibility. No API contract, live credentials or real screen reader are included.
- Inputs, common secrets and sensitive fields are masked on a best-effort basis. Review screenshots and text before sharing. Reports stay local. Test and generated data are ignored by Git.
- Use `python -m lab example.org --provider auto --sessions 1` to try the URL path from the CLI. The CLI needs explicit `--allow-paid` and a positive `--budget-usd` within the configured limit for any paid request. The original upstream and manual generator commands have separate billing behavior. The Lab supports tested request formats for both APIs. Automated tests use simulated provider responses.
