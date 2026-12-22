# Flock

Flock is a local agent workshop. Stage implementation and acceptance evidence are tracked in `BUILD.md`; the current dependency and model-licence inventory is in `DEPENDENCIES.md`.

## Requirements

- Python 3.11 or newer. The CLI and test suite use only the Python standard library.
- Optional: Ollama with an already installed model. No model is pulled automatically.

Application data is kept in `%LOCALAPPDATA%\Flock\flock.sqlite3` on Windows and `$XDG_DATA_HOME/flock/flock.sqlite3` (or `~/.local/share/flock/flock.sqlite3`) on Linux. Use `--data-dir` to choose another local disk directory. Do not place the live SQLite database on a network share.

## Quick start

Windows PowerShell:

```powershell
cd C:\Users\imedt\Flock
.\Start-Flock.ps1
```

Keep that terminal open, then open `http://127.0.0.1:8765/` and enter the one-session access code shown in the terminal. If port 8765 is already occupied, run the script with `-Port 8766`.

In Desk, open **Playground** to try a single release-readiness fixture with two synthetic seats. This preview is deterministic and runs only in the browser. It does not call a model, start a job, execute tools, or save a result. Interviews, appeals, the full seat roster, and Bot Forge are not part of this preview.

For individual CLI commands and acceptance checks:

```powershell
cd C:\Users\imedt\Flock
py -3 -m unittest -v
py -3 -m flock_app doctor
py -3 -m flock_app models
py -3 -m flock_app ask "Summarise this task" --project demo --model "exact:tag"
py -3 -m flock_app jobs
py -3 -m flock_app show 1
py -3 -m flock_app resume 1
py -3 -m flock_app cancel 1
py -3 -m flock_app inspect --root C:\path\to\project --path settings.json
py -3 -m flock_app search retry_count --root C:\path\to\project
py -3 -m flock_app symbols --root C:\path\to\project --path app.py
py -3 -m flock_app memory add Chromatica "Atlas and Sol are both men" --status source_observation --source fixtures\chromatica\canon.md --quote "The twin brothers, Atlas and Sol, are both men."
py -3 -m flock_app memory search Chromatica "twin brothers"
py -3 -m flock_app memory context Chromatica "record shop" --tokens 3000
py -3 -m flock_app llama inspect-runtime --binary C:\tools\llama-server.exe --required-isa avx2
py -3 -m flock_app llama inspect-gguf --model D:\OllamaModels\blobs\sha256-60e05f2100071479f596b964f89f510f057ce397ea22f2833a0cfe029bfc2463
py -3 -m flock_app llama serve --binary C:\tools\llama-server.exe --model C:\models\model.gguf --required-isa avx2 --threads 4 --context 2048
py -3 -m flock_app studio preflight
py -3 -m flock_app desk
py -3 -m flock_app desk --tailscale-host your-machine.your-tailnet.ts.net
```

POSIX shell:

```sh
cd /path/to/Flock
python3 -m unittest -v
python3 -m flock_app doctor
python3 -m flock_app models
python3 -m flock_app ask "Summarise this task" --project demo --model "exact:tag"
python3 -m flock_app jobs
python3 -m flock_app show 1
python3 -m flock_app resume 1
python3 -m flock_app cancel 1
python3 -m flock_app inspect --root /path/to/project --path settings.json
python3 -m flock_app search retry_count --root /path/to/project
python3 -m flock_app symbols --root /path/to/project --path app.py
python3 -m flock_app memory add Chromatica "Atlas and Sol are both men" --status source_observation --source fixtures/chromatica/canon.md --quote "The twin brothers, Atlas and Sol, are both men."
python3 -m flock_app memory search Chromatica "twin brothers"
python3 -m flock_app memory context Chromatica "record shop" --tokens 3000
python3 -m flock_app llama inspect-runtime --binary /path/to/llama-server --required-isa avx2
python3 -m flock_app llama inspect-gguf --model /path/to/model.gguf
python3 -m flock_app llama serve --binary /path/to/llama-server --model /path/to/model.gguf --required-isa avx2 --threads 4 --context 2048
python3 -m flock_app studio preflight
python3 -m flock_app desk
python3 -m flock_app desk --tailscale-host your-machine.your-tailnet.ts.net
```

To test plumbing without making a model call, use `ask "fixture" --model fixture --simulate`. The result is explicitly marked `SIMULATED`. `--ephemeral` keeps prompt and answer in process memory and forfeits crash recovery. Ollama on loopback is labelled upstream-unverified; Ollama may keep its own records. Use `--sensitive` only with the simulated ephemeral fixture until a runtime can prove offline operation.

To see a job survive an outage across two separate processes without calling a model or provider, run `py -3 fixtures\recovery_demo.py` on Windows or `python3 fixtures/recovery_demo.py` on POSIX. The script uses a temporary database, marks every phase `SIMULATED`, and removes the database when it exits.

FLOCK jobs use a caller-scoped MSI Control Tower bridge at `127.0.0.1:8750`. The bridge is disabled by default and accepts only exact installed model tags on its allowlist. When enabled, it requires the Tower's FLOCK mode, a caller token, and an exclusive GPU admission reservation. FLOCK writes its job and checkpoint state to its own SQLite database; the Tower keeps only the reservation/fencing metadata and serves results to the matching caller. FLOCK does not send generation requests directly to Ollama or through the general `/v1` proxy. FLOCK never changes `OLLAMA_MODELS`, downloads weights, inherits proxies, follows redirects, or sends prompts to a remote model service. Upstream locality and retention remain unverified.

FLOCK's job runner has one typed `LocalModelAdmission` boundary. Production jobs use only the `TowerAdmissionAdapter`; an exact `adapter_key` is saved with each job. Resume refuses to switch a fixture or unsupported job to the production route, and direct Ollama remains rejected before dispatch. The only alternate adapter in this repository is an explicitly injected test fixture that binds an ephemeral `127.0.0.1` server, carries a visible `SIMULATED` label, and returns fixture text. It is not an installed route, a real model, or evidence that Tower controls other programs.

Stage 2 offers bounded project inspection, search and Python AST symbol lookup. Exact patch actions are staged under the Flock application data directory and require the proposal's approval digest before apply. Only the bundled `retry_count: 3 -> 0` JSON fixture has an independent validator; other files are marked for manual review. No arbitrary project tests or shell commands are run. Applied changes have a hash-checked backup, journal, recovery and undo path.

Stage 3 memory is explicitly project- and visibility-scoped. Additions default to suggestions; only `memory confirm` records author-confirmed canon. Cited excerpts carry their source path, SHA-256 and exact quote offsets. `memory rebuild` invalidates changed sources and rebuilds derived search data; `memory forget` removes a node and its search entries. SQLite backups may retain deleted data until those backups are removed. Context receipts reserve output and tool space, show estimates and exclusions, and expand linked context by at most two hops. No embeddings or cross-project retrieval are used.

Stage 4's `llama serve` is an explicit foreground CPU-only worker. Inspect the exact binary and its documented minimum ISA before launching it. Flock checks the binary architecture, current OS-enabled CPU features, GGUF header, model digest, free RAM and fixed safety headroom. A local address cannot verify upstream locality, so sensitive jobs remain blocked until a runtime proves offline behaviour. Never move Ollama blobs or use a server build whose requirements are unknown.

Stage 4A privacy preflight is available with `python -m flock_app studio preflight`. It currently exits blocked because this build cannot prove OS-level isolation. The in-memory image backend is simulation-only; no private or ordinary image generation is enabled yet.

Stage 5's optional desk starts with `python -m flock_app desk`. It binds only `127.0.0.1`, prints a one-session access code in the terminal, and requires that code before showing local jobs. Resume and Stop are explicit actions. Without the optional Tailscale hostname and manual Serve command, phones and other devices cannot reach it. Private Studio remains unavailable from the desk.

The Desk's **Start work** route defaults to **Local · this computer (MSI)**. Click **Refresh installed local models** to ask the configured Tower admission bridge for exact installed model names, select one, enter a project and objective, then click **Start local job**. This is an explicit user action; there is no model inventory polling or fallback. If the bridge is unavailable or disabled, the desk reports that and starts no generation. FLOCK does not bypass Tower by calling raw Ollama. Current MSI evidence says the Tower bridge is disabled, so real local dispatch remains gated until its separate admission checks pass. Marking work private or sensitive blocks durable local jobs and cloud previews while locality/isolation remain unverified. Synthetic route coverage is available with `py -3 -m unittest -v test_stage1.Stage6ConnectionsTests test_stage1.Stage6WebHandoverTests`.

The same route picker includes **OpenAI API · api.openai.com** as an optional, preview-only route. Enter the exact model name configured for your API project and an objective; optional excerpts are sent exactly as shown, and no project memory is added. Preview displays the Responses API JSON payload, destination, provider/model binding, payload bytes, zero requests so far, and unknown cost. Approval binds to the payload digest and expires; changing the model, objective or excerpts clears approval. **Send remains locked** because FLOCK cannot verify a hard zero-spend limit for this API key. A ChatGPT subscription does not establish OpenAI API billing eligibility. The desk does not ask for, store, or log an API key; there is no live OpenAI dispatch, retry, or automatic provider failover in this build. The request contract was exercised only against a loopback fixture. Official references checked 2026-12-17: [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart), [Responses API create](https://developers.openai.com/api/reference/resources/responses/methods/create), and [ChatGPT/API billing separation](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).

The Connections view keeps ChatGPT, Grok and Gemini manual-only because identity, plan eligibility and hard zero-spend limits have not been verified. Manual task handover previews the exact text and binds one-time approval to its digest. Copy and opening the provider site are separate user actions; no provider request is made by Flock. Do not include private writing or credentials.

The Desk **Personas** view holds strict version 1, owner-authored or owner-reviewed curated persona packs in the current session. It shows the six Room M seats and the human-started dry-run sequence: brief → Consensus verdict → proposed build → Customer test → Traffic draft. Start with the synthetic Consensus fixture; it is not a real Room M decision or a supplied personal profile. Import validates bounded data-only JSON and rejects URLs and filesystem paths. The exact prompt preview marks examples and notes as untrusted quoted context, excludes profile-private notes by default, and includes task text only in the current preview. No persona is active on jobs or starts a model. Save and removal are explicit local actions; signing out, session expiry, and **Clear session preview** clear in-memory profile and preview data. Plain text and optional Ollama Modelfile export require a current preview; a Modelfile requires the user to type its exact base model name. Export does not check or start a runtime; its syntax follows the [Ollama Modelfile reference](https://docs.ollama.com/modelfile). Use the five-question manual rubric shown in the view; no model-quality claim is made. The first implementation is synthetic-fixture evidence only. To run it: `py -3 -m flock_app desk`, open **Personas**, load the synthetic Consensus pack, preview it, inspect the complete prompt, and optionally export plain text. The next step is to obtain an actual owner-reviewed persona pack, then conduct a human-scored local comparison when the separate local inference/admission gate is cleared.

Stage 7 replay commands are available with `python -m flock_app replay --help`. Case import requires `--opt-in`; cases must be ordinary-scope and credential-free. `replay compare` scores pre-collected output fixtures. `replay compare-local` makes a bounded four-call comparison between two exact installed Ollama models using exactly two opted-in held-out cases; it alternates model order, never pulls models, and never adopts automatically. It reports strict exact-match, latency, tool-call, failure and observable memory metrics; memory is reported as unknown when the runtime does not expose it, and Ollama locality/retention remain unverified. A single canary is plumbing evidence, not a model-quality benchmark. Adoption requires the explicit `--approve` flag and a candidate win without task-type regressions; rollback restores the preceding label. The desk Finish card is deterministic and reads persisted ordinary-scope state without model calls.

Use `python -m flock_app backup create C:\path\on\local\disk\flock.sqlite3` for a consistent SQLite snapshot, and `backup verify PATH` before restore. Restore only after stopping the desk and other Flock processes; it requires both `--app-stopped` and the exact backup SHA-256 printed by `backup verify`. Restore creates a pre-restore snapshot automatically. Backups may retain prior ordinary job content until those backup files are removed.

To prepare an explicitly selected tailnet hostname, pass `--tailscale-host your-machine.your-tailnet.ts.net`. Flock still binds to loopback and prints the exact `tailscale serve --https=443 http://127.0.0.1:PORT` command; it does not run it or change Tailscale configuration. Only run that command if you want to share the ordinary desk over your tailnet. Sign in with the terminal code, and revoke device access in the Tailscale admin console. Private Studio and worker pairing remain unavailable.

## Seed

`flock.py` is the supplied experimental text-only seed. It remains separate and runnable; its database is separate from the production package. Do not use it for private writing.

### Windows pinned CPU test session

From the source folder, run:

    .\Start-Flock.ps1 -CpuKit 'C:/path/to/approved-kit'

Use the localhost URL and one-session code shown in the terminal, then select
qwen3-1.7b-cpu in Desk. The kit must already contain the pinned CPU runtime
archive and model listed in FLOCK-Desk-CPU-QA-v0.2.md. Nothing is downloaded.
This is a loopback-only test session with disposable Desk data, no cloud
fallback, and no saved changes to your normal Desk. Press Ctrl+C to stop it.
Without -CpuKit, the Windows launcher behaves as before.

In the optional Windows CPU test session, Playground also runs a fixed release-evidence exercise on the pinned local CPU model. Its answer is shown separately from the simulation; a fixed answer key flags incorrect results. It cannot release anything or run tools.

### Integration review
See [FLOCK integration evidence](FLOCK-INTEGRATION-EVIDENCE.md) for verified checks and open release gates.
