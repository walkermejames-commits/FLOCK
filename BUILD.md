# Flock build record

Updated: 2026-12-13

## Workspace inspection

- Source archive extracted into `C:\Users\imedt\Flock`.
- No Git repository or pre-existing changes were present. The supplied `flock.py`, `test_seed.py`, `START.txt`, and `FLOCK.md` are preserved.
- Windows 11 environment; Ollama executable is installed. `OLLAMA_HOST=127.0.0.1:11434` and `OLLAMA_MODELS=D:\OllamaModels` are visible to this shell.
- D: contains existing Ollama manifests including `qwen2.5-coder:7b` and `qwen3.5:4b`. However, the running Ollama API and `ollama list` reported zero installed models during inspection. This appears to be a service environment/configuration mismatch; Flock does not restart services or change model files.
- Python 3.12.10 was installed per the user's instruction using the Python Software Foundation package from the `winget` source. No project dependencies were installed.
- The installer added its Python 3.12 and Launcher directories to the user PATH. The active Codex shell initially retained its old PATH; it was refreshed for verification and `py -3` now resolves to Python 3.12.10.
- Hardware target (MSI Cyborg) is from the specification; actual host identity/GPU measurements remain unverified.

## Stage status

| Stage | Status | Evidence |
| --- | --- | --- |
| 1: durable answer jobs | Implemented; local answer verified, locality unverified | Stage 1 failure/recovery checks pass. A real ephemeral `qwen3.5:4b` answer returned `LOCAL_OK` after correcting the Ollama model-store path and cold-start streaming timeout; see Local model recovery below. |
| 2: bounded inspect/propose/apply | Implemented core; isolation and filesystem race gates partial | Bounded disposable-copy plan/inspect/propose/report loop, persisted budgets, JSON action validation, diff approval binding, exact apply, hash-guarded undo, and multi-file journal recovery are implemented. Fixture and bundle checks pass. See remaining gates below. |
| 3: cited project memory | Implemented; FTS5 available on this Python SQLite build | Project and visibility scoped nodes/edges, exact source citations, explicit canon confirmation, source invalidation, deletion/index purge, export/rebuild, context receipts and two-hop graph expansion are implemented. Chromatica synthetic demo passes. |
| 4: CPU and llama.cpp audition | Partial; no installed llama.cpp runtime or safe model fit | Runtime/CPU/architecture inspection, GGUF hash/header inspection, CPU-only loopback launch gate, bounded local streaming adapter, TTFT/rate measurements and measured routing helpers are implemented. Synthetic checks pass; actual generation and benchmark gates are unverified. |
| 4A: Private Studio and image generation | Partial; private render correctly disabled | Process-memory voice/session contract, stop/quick-hide clearing, explicit adult gay-men request checks, exact preview fields and a SIMULATED renderer are implemented. No actual image renderer is installed or verified. |
| 5: desk and private network | Partial | Authenticated loopback desk, responsive static UI, optional Tailscale host allowlist, and in-memory typed worker envelope tests exist. Real tailnet TLS, peer transport, enrollment/revocation and peer-result verification remain disabled/unverified. |
| 6: optional cloud handover | Partial; spend locked | Provider contracts, manual adapters, exact-digest one-use consent, credential filtering, private-mode block and untrusted reply labeling. No live providers, keys, routing or checkpoint fallback. |
| 6A: existing AI connections | Partial; manual-only | Four provider cards, exact packet preview, digest-bound one-time approval, explicit clipboard/open buttons and untrusted reply display. Credentials/auth/billing verification/model discovery remain disabled. |
| 7: replay bench and Finish | Partial; local fixture evidence | Opt-in held-out replay scoring/adoption rollback CLI/API and deterministic Finish card are implemented. Evaluation on actual model outputs, richer Finish dismissal persistence and real model benchmark remain unverified. |

## Stage 1 acceptance checks

- Python 3.12.10 available via Python Software Foundation installer; verify new shell PATH below.
- `py -3 -m unittest -v`: 18 tests, 17 passed, 0 failed, 1 skipped (Python 3.12.10; includes 3 supplied seed tests).
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`: passed.
- `doctor`: Windows 11; 16 CPU cores; RAM observed 16,087 MiB total / 1,133 MiB available on the latest check (recent samples ranged 1,133–2,036 MiB); GPU unknown. This is a live snapshot, not a sustained benchmark.
- Simulated transcript: `ask` created job 1; output explicitly said `SIMULATED; no model call`; `jobs` showed `done`; `show 1` showed the four states `queued`, `running`, `verifying`, `done` and the saved fixture answer. The demo database is under the OS temp directory, not the application data directory.
- Tests cover duplicate concurrent claim, saved completion/no re-call (process-restart equivalent), cancellation fencing, cancellation between response chunks, malformed JSON, model identity and completion checks, server outage, mid-stream failure/retry, 429 Retry-After parking and cooldown using an injected clock, and expired-lease reclaim with a new fence.
- Runtime locality remains unverified. Sensitive persistent jobs are blocked; the only sensitive fixture path is simulated and ephemeral.
- At the initial Stage 1 check, no Ollama inference had run: the API reported no models and the available-memory snapshot was 1.1 GiB. The later local-model recovery below resolves the model-list issue and records a successful ephemeral answer. No model files were moved or downloaded.
- The seed and new package tests passed, but complete process-kill and real network mid-stream tests remain unverified; current recovery tests simulate those outcomes.

## Stage 2 acceptance checks

- Stage 2 checks cover bounded action parsing and loop counters across resume; retry_count validator rejection of `false` and unrelated edits; disposable staging; unchanged original before approval; apply/undo; stale approvals; multi-file apply/undo, stale member refusal, and interrupted bundle recovery; caller/definition ranking; and timeout fixture behavior for 0, `None`, and 5.
- One symlink test was skipped because symlink creation is unavailable in this environment. Traversal rejection passed.
- Generic exact-text proposals are staged and marked for manual review. The independent retry-count validator applies only when its fixture precondition is present.
- `edit-start --simulate` was exercised against a temporary project: one file copied, one tool call, two explicit simulated inference steps, verified retry_count diff, source unchanged before approval, exact apply, then byte-for-byte undo.
- Remaining Stage 2 gates: symlink creation was unavailable, so junction/symlink escape tests are only partly verified; path checks are not race-free handle-based protection against a hostile concurrent junction swap; crash recovery covers prepared multi-file apply rollback but not every journal/backup/disk-full boundary; the trusted timeout fixture ran in-process and no general isolated project-test runner exists. No arbitrary project test runner is exposed. Generic code proposals therefore remain manual review only.

## Stage 3 acceptance checks

- `py -3 -m unittest -v`: 29 tests run, 28 passed, 0 failed, 1 skipped (symlink creation unavailable). Includes seed, Stage 1, Stage 2 and Stage 3 checks.
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`: passed.
- `py -3 -m flock_app --help`: passed; exposes the `memory` command group.
- Chromatica fixture confirms Atlas and Sol are both men in author-confirmed canon. Searching the contradictory draft finds the exact cited phrase “Sol tucked her sister's letter”; the draft bytes and canon remain unchanged. A correction is saved as a linked suggestion and the prior conflict is superseded, not rewritten into the manuscript.
- Cross-project search returned zero results; visibility filtering excluded a private note from ordinary search; cross-project edges were refused. Context receipts reserve output and tool budgets, include linked notes up to two hops, and mark token counts as estimates.
- A changed source hash invalidates dependent citations; `memory forget` removes FTS and term-index rows. Export includes only the requested project's nodes and edges. Backups may retain earlier content until removed.
- CLI walkthrough with a temporary SQLite database added a cited conflict and `memory search Chromatica sister` returned its exact excerpt and source path/hash/offsets. No model/provider calls were made.
- Runtime indexes here use SQLite FTS5. The plain indexed-term fallback is implemented but this host's FTS5 was available; fallback runtime execution is unverified.
- Known limitation: correction suggestions are not auto-detected by a model; a user or other trusted caller records a conflict/correction explicitly. No embeddings, retrieval across projects, or memory use in Stage 1 answer generation have been added.

## Overall acceptance run after Stage 3

- `py -3 -m unittest -v`: 29 tests, 28 pass, 1 skipped, 0 failures.
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`: passed.
- `py -3 -m flock_app --help`: passed.
- At the Stage 4 audition check, no actual Ollama model request had been made. The later local-model recovery below records a successful ephemeral answer. Model storage remains on D:.

## Stage 4 acceptance checks

- Full suite after Stage 4 additions: `py -3 -m unittest -v` ran 34 tests, 33 passed, 0 failed, 1 skipped (symlink creation unavailable). `py -3 -m compileall -q flock_app fixtures test_stage1.py`, `py -3 -m flock_app --help`, `py -3 -m flock_app llama --help`, and `py -3 -m flock_app doctor` passed.
- Current non-elevated hardware snapshot: Intel Core i7-12650H, 10 physical / 16 logical cores, x86_64; Windows reports SSE2, AVX and AVX2 available. RAM 16,087 MiB total; latest free sample 3,576 MiB (varies between samples). NVIDIA GeForce RTX 4060 Laptop GPU: 8,188 MiB total, 7,956 MiB free at query time. MSI Cyborg chassis identity is not independently verified. Dell Latitude and HP Z420 worker measurements are unknown; no peers are connected.
- `llama-server` and `llama-cli` were not found on PATH. No llama.cpp binary was installed or launched.
- Read-only inspection of D: manifests found Qwen 2.5 Coder 7B and Qwen 3.5 4B GGUF data inside existing Ollama blobs. The Qwen 2.5 model blob header is GGUF v3, 339 tensors, 34 metadata entries, 4,683,074,048 bytes; its streamed SHA-256 matches its Ollama blob digest. The Qwen 3.5 manifest also includes model and projector GGUF blobs. Files were not moved or changed.
- `python -m flock_app llama inspect-gguf` on the Qwen 2.5 blob measured 2,656,673,792 available RAM bytes at inspection time, below model-file size plus the 2 GiB OS headroom. Launch was correctly not attempted. Latest snapshots remain variable; neither CPU nor GPU inference readiness is claimed.
- Five synthetic Stage 4 checks cover PE architecture parsing, unknown ISA blocking, GGUF validation and memory floor, CPU-only loopback flags/proxy-free environment, streaming identity/completion checks and TTFT/rate measurement, plus measured routing and transfer-overhead decisions. These prove plumbing only. No cold-load, peak memory, tokens/s, structured-edit accuracy or citation benchmark was measured on a real runtime.
- Build ISA requirement is an explicit operator input because executable headers do not reliably disclose compile-time ISA. Before using `llama serve`, check the exact binary's documented build requirements and pass its minimum ISA. Current host features are measured, but no binary build was available to cross-check.
- `winget search/show --id ggml.llamacpp` found version `b13171` with a portable Windows x64 Vulkan installer and a VCRedist dependency. It was not installed: this does not establish a CPU-only build or supported runtime ISA, and no safe local generation is currently possible with measured memory. No weights were downloaded.
- Stage 4 is partial. The Dell/HP capability rows, real llama.cpp build/runtime, model generation and accuracy benchmark remain unverified. The Ollama API still reports 0 models; upstream locality is unverified. The existing model blobs remain under D:.

## Stage 4A acceptance checks

- Full suite: `py -3 -m unittest -v` ran 38 tests, 37 passed, 0 failed, 1 skipped (symlink creation unavailable). `py -3 -m compileall -q flock_app fixtures test_stage1.py` passed.
- `py -3 -m flock_app studio preflight` returned `blocked` and exit code 3. All 12 mandatory checks show unknown: dedicated desktop process, OS network denial, reviewed fixed workflow, trusted read-only weights, history/previews/caches disabled, process-tree monitoring, output scope checker, remote access disabled, workstation lock hook, and crash/temp audit. The backend cannot be enabled by imported booleans.
- Four Stage 4A tests cover the explicit adult gay-men kitchen scene ages 38 and 45, exact request preview/no hidden rewrite, simulated-only output, fail-closed private render, exclusion of unknown ages/real-person likeness/uncertain consent/photorealistic human nudity, and stop locking/clearing in-memory state.
- `SimulatedMemoryBackend` produces only a labelled fixture byte string, not pixels; it never reports a verified privacy state. The session API has no database, export, resume or replay method. Python cannot guarantee secure erasure of RAM/GPU buffers; OS paging, hibernation, crash dumps, screen capture and admin access remain risks.
- ComfyUI was not found on PATH, running process list, or the targeted common install paths checked (`C:\ComfyUI`, user profile, `D:\ComfyUI`, `D:\AI\ComfyUI`, `C:\AI\ComfyUI`). This is not an exhaustive disk search. No image model was loaded and no weights were downloaded.
- Stage 4A remains partial by design: no dedicated desktop process, actual image worker, network isolation, output moderation, encrypted vault, quick-hide UI, image persistence audit or live ComfyUI integration. Private rendering must remain disabled until those controls can be demonstrated.

## Stage 5 acceptance checks

- Full suite before the opt-in Tailscale host test: `py -3 -m unittest -v` ran 41 tests, 40 passed, 0 failed, 1 skipped. The added Tailscale host test also passes; rerun the full suite below before commit.
- The optional standard-library desk binds strictly to `127.0.0.1`, prints an ephemeral one-time code, accepts one login, stores only in-memory six-hour session/csrf tokens, and exposes no private-session content or peer routes. It validates Host, Origin and CSRF, uses HttpOnly/SameSite cookies, CSP, no-store, and no access logs. Job resume requires a user POST and a single worker lock; idle polling performs only SQLite reads.
- Three local HTTP tests cover unauthenticated denial, wrong Host/Origin, one-time token, CSRF, logout cookie invalidation, content security headers, explicit resume, single-worker exclusion, ordered event retrieval, and no external resources. Model content is rendered using `textContent` rather than HTML.
- The locally served desk includes Desk, Jobs, Memory, Machines, Changes and Privacy views; responsive layout, keyboard focus, reduced-motion styling, touch-sized controls, accessible status announcements, and a custom inline duck emblem. JavaScript refresh/poll behavior and static assets were inspected through tests; physical-device and keyboard-only tests remain undone.
- Visual check in the local browser at 390×844 and 768×1024 showed the phone navigation scrolls horizontally without clipping the task panel, while the tablet view uses the two-column layout. The browser viewport was reset after the check. This is a desktop browser viewport simulation, not a physical iOS device or assistive-technology test.
- A phone or tailnet device cannot currently access the desk because the manual Serve command was not run. Device revocation, pairing codes, authenticated worker channels, scoped worker pulls, and lost/forged peer reply checks remain unimplemented. Coordinator restart recovery is covered only by Stage 1 SQLite job tests.
- Tailscale CLI 1.104.5 reports `serve --https` support. `--tailscale-host` now allowlists exactly one validated `.ts.net` Host and HTTPS Origin while the app continues binding to 127.0.0.1. The app prints a manual `tailscale serve --https=443 http://127.0.0.1:PORT` command; it never runs it, and the tailnet route is not enabled. Mocked-host checks reject wrong hosts and HTTP origins. Actual certificate, tailnet ACL, device revocation and remote device access remain unverified.
- No Tailscale configuration, firewall setting, service, public listener, external model call, or background model job was created.
- Stage 5 is partial. The local desk is usable from a browser on this computer; private network access and multi-machine work remain unavailable.

## Next commands

From a fresh PowerShell session:

```powershell
cd C:\Users\imedt\Flock
py -3 --version
py -3 -m unittest -v
py -3 -m flock_app doctor
py -3 -m flock_app models
py -3 -m flock_app connections
py -3 -m flock_app replay status
```

The earlier empty-model incident is resolved: the active Ollama API currently reports three models from `D:\OllamaModels`, with a live local inference check recorded below. Do not move or pull models. Stage 5's authenticated local desk and opt-in Tailscale Host/Origin allowlist are implemented, with actual Serve access still disabled. Stage 5 worker envelope plumbing is test-only and has no network transport. Stage 6/6A's interactive digest-bound manual handover flow and Stage 7 fixture loop are present; remaining work is limited to release evidence and gated integrations.

## Stage 5 continuation — typed worker envelope checks
- Implemented `flock_app/workers.py` as an in-memory pairing/envelope contract: single-use expiring pairing code, per-project/per-path scope, deterministic task allowlist, content hashes, explicit resource ceilings, HMAC tamper detection, reply-size validation, replay rejection, revocation and `untrusted_worker` result labeling.
- Three Stage 5 worker tests cover single-use/expired/revoked credentials, scoped/hash-bound typed jobs, resource/task limits, forged envelopes, duplicate reply, and the fact that a correctly signed worker answer remains untrusted.
- Fixed a discovered replay diagnostic/validation issue: duplicate accepted replies now fail as duplicates before the consumed authorization lookup; non-text/oversized replies are refused.
- Full check after fix: `py -3 -m unittest -v` — 49 tests, 48 passed, 1 skipped, 0 failures. Skip remains symlink creation unavailable. `py -3 -m compileall -q flock_app fixtures test_stage1.py`, `py -3 -m flock_app connections`, `py -3 -m flock_app --help`, and `git diff --check` passed.
- Worker exchange is only an in-process test contract. HMAC is not peer identity or authenticated encryption. No socket, Tailscale peer channel, device enrollment/revocation, coordinator lost-peer recovery, or remote result verification exists. Keep worker networking disabled.

## Stage 6 — optional cloud handover (partial, spend locked)
- Added `flock_app/connections.py`: typed provider/state cards, adapter contract, bounded handover packet, SHA-256 packet digest, credential-pattern rejection, short-lived single-use consent bound to exact destination and packet, manual-only adapters, and untrusted imported replies. Private packets are refused. Automated external calls are blocked; no key or provider account is configured.
- Added `py -3 -m flock_app connections`; the observed output lists Local, ChatGPT, Grok, Gemini. ChatGPT/Grok/Gemini report `manual_only`, `automated_inference=false`, and `spend_eligible=false`. The local entry reports permission needed because Ollama locality is unverified. Provider call counter stays at zero.
- Four Stage 6 mock checks passed: no route is spend eligible, metered/unknown routes fail closed, packet consent rejects changed/expired/reused input, credentials/private data are refused, and imported prompt-injection text remains labeled untrusted and requires review.
- Remaining Stage 6 gaps: job checkpoint integration and mock 429 continuation/cooldown, OS credential-store integration, provider live auth/discovery, and per-task model routing UI. No provider calls were made.

## Stage 6A — Connections screen (partial, official references checked 2026-12-13)
- Added a responsive Connections view to the local desk with Local, ChatGPT, Grok and Gemini cards, route/account/spend statements, provider home-page links, clipboard-sync warning, and Private Studio lockout text. Manual route links contain no prompt text. Provider page is local-only static content; no browser automation, clipboard reads, credential collection or cloud calls.
- Rechecked official references on 2026-12-13 via HTTPS GET (HTTP 200): [OpenAI SIWC OSS token sharing](https://developers.openai.com/siwc/token-sharing-open-source), [ChatGPT/API billing separation](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform), [xAI pricing](https://docs.x.ai/developers/pricing), and [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing). The SIWC page includes a required interest-form/eligibility step plus installation-specific persistent host ID and browser OAuth flow. I did not register an application or initiate account authorization; eligibility, licensing for this Flock distribution, current plan entitlements, and owner-account states remain unverified. Therefore ChatGPT stays manual-only. Grok metered API and Gemini unknown billing stay manual-only as required.
- Stage 6A acceptance remains partial: no external metadata/generation calls, no ChatGPT SIWC implementation, key vault, dynamic provider model list, account/workspace binding, workspace/quota verification, disconnect/revocation flow, or provider account walkthrough. The manual task builder is live on the local desk. All cloud paths stay unavailable in Private Studio. No live test or account data was used.

## Current next step
- Stage 7 fixture acceptance is implemented. Continue the Release prompt's feasible checks (offline network/DNS capture, idle request observation, backup/restore and failure matrix) and record each as passed/failed/unverified. Keep private data out of replay and Finish.
- Preserve disabled external-provider, image, and peer paths until their authorization, isolation and transport gates can be proven. Do not register accounts, expose network services, or download weights.

### Stage 6A manual handover implementation
- Added authenticated local API routes for connection cards and packet preview/approval/prepare/cancel. Requests require the same session, origin, Host and CSRF controls as the desk. Approval IDs remain in memory, are bound to one session, exact packet digest and chosen provider, and are single-use. There is no outbound provider request.
- Connections screen now collects explicit ordinary-scope fields, previews exact outgoing text, then separately approves the exact digest. Only after approval are the explicit Copy and Open buttons enabled. Copy uses the clipboard only on a direct user click and warns about sync; Open targets a fixed official homepage without putting prompt text in a URL. External reply paste is displayed with `textContent` as `UNVERIFIED MANUAL REPLY`; no tools consume it and it is not persisted.
- Unknown packet fields, private flag, malformed hashes, credential-like strings, stale/changed digest, other-session approvals, missing CSRF, cancelled/used approvals and expired approvals are refused. No account setup or key input is offered.
- Two authenticated local HTTP tests cover preview, altered digest refusal, exact approval, selected destination, one-use prepare and private/CSRF rejection. Combined Stage 6/6A tests: 6 connection-contract tests plus 2 HTTP handover tests.
- Most recent full suite: `py -3 -m unittest -v` — 51 tests, 50 passed, 1 skipped, 0 failures. `py -3 -m compileall -q flock_app fixtures test_stage1.py`, `py -3 -m flock_app connections`, `py -3 -m flock_app --help`, `git diff --check`, and `node --check flock_app/web_assets/app.js` passed. The skipped case is symlink creation unavailable.
- Still partial: packet fields are user-entered and not auto-built from a verified job checkpoint; pasted responses are not linked to a durable local task or shown as a structured diff; account/workspace aliases, authenticated connections, provider model discovery, mock quota fallback/cooldown and SIWC remain absent. Nothing can silently dispatch or switch providers.

## Stage 7 — replay bench and Finish (in progress)
- Added opt-in ordinary-scope case storage with credential-pattern rejection, held-out-only comparison, strict exact-match outcome scoring, per-task regression reporting, tool-call/latency/memory/failure counters, explicit approval before adoption, and rollback to the prior rule. CLI supports case import, pre-collected comparison results, status, explicit adoption and rollback. No model is called by the bench itself; real candidate output generation is unverified.
- Added a deterministic Finish-card function and authenticated desk endpoint. Cards exclude jobs whose policy snapshot declares non-ordinary sensitivity and exclude private memory nodes. The UI presents job evidence, persisted next action, approved ordinary scene decisions and open memory conflicts; code runs present their blocker and pending patch without calling a model. Pin/dismiss are currently session-only in browser memory.
- Stage 7 tests cover opt-in/private/credential rejection, held-out-only results, exact-match scoring, measured counters, no regression adoption, explicit approval, rollback, deterministic model-free Finish output and private-memory exclusion. Additional CLI scoring check uses pre-collected fixture output and makes no provider calls.
- Remaining: real model A/B measurement is blocked by the absent safe local runtime/model; UI Finish dismissal/pinning state and rich task-type-specific five-minute actions need review. No silent training or automatic adoption exists.

## Stage 7 acceptance run and Release prompt (2026-12-13)
- Full suite on the clean test profile: `py -3 -m unittest -q` — 56 tests, 55 passed, 1 skipped, 0 failures. The sole skip is symlink creation unavailable in this environment.
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`, CLI help for Flock and replay, `node --check flock_app/web_assets/app.js`, and `git diff --check` passed.
- Replay CLI smoke check returned `active_label=baseline`, `opt_in_cases=0`, `held_out_cases=0`, `private_cases=0`; no model or provider calls. The benchmark comparison acceptance uses pre-collected mock outputs, tests two held-out cases, catches task regressions, and proves explicit adoption/rollback.
- Finish card synthetic novel test produced the same result twice with the model disabled, showed the saved approved decision and next action, and excluded private memory. Browser UI now has the Finish card, Dismiss and Pin for this session. No durable private content is written.
- Manual HTTP handover acceptance exercised preview, exact digest approval, destination binding, one-use prepare, CSRF, private lockout and zero provider calls. The visible local Connections screen was opened in the in-app browser and shows all four providers and the packet form; no outgoing packet was prepared or copied in that walkthrough.
- Measured this Windows 11 host (Python 3.12.10): `replay status` startup+SQLite init 0.294 s; active desk working set 82.9 MiB / private bytes 25.6 MiB. These are single snapshots, not sustained benchmarks or a 16 GB/GPU inference result.
- Release prompt gates still unverified: controlled offline network/DNS capture, ten-minute real idle capture, clean-machine restore/disk-full/interrupted-write matrix, low-memory recovery, physical iPhone/iPad and assistive-technology use, Dell/HP workers, actual tailnet/device revocation, image privacy audit, exact installed-model provenance/licence verification, and release package/uninstall verification. A local Ollama answer has since been verified below; runtime locality remains unverified. No weights were downloaded or moved.
- Current work remains Stage 7/release partial. Next executable command: `py -3 -m unittest -q`; next engineering task: gather release evidence that is possible without provisioning accounts, enabling network exposure, installing services, or downloading model weights. Keep incomplete integrations disabled.

### Release recovery check — SQLite backup/restore
- Added `flock_app/backups.py` and `python -m flock_app backup create|verify|restore`. Backup uses SQLite's online backup API, verifies `PRAGMA integrity_check`, reports SHA-256 and schema tables, and keeps files local. Restore requires exact digest confirmation and `--app-stopped`; it writes a pre-restore snapshot and attempts rollback from that snapshot on failure.
- Temporary-database acceptance passed: create backup, verify digest/integrity, reject wrong digest without modification, restore the selected snapshot, verify restored row, and inspect pre-restore snapshot containing the later edit.
- This does not prove crash recovery under power loss/disk full or coordinate concurrent app processes. Shut down all Flock processes before restore as required by the CLI. Backups may retain ordinary content after deletion.
- Fresh release check after backup, replay interruption and idle-poll coverage: `py -3 -m unittest -q` — 59 tests, 58 passed, 1 skipped, 0 failures. `py -3 -m compileall -q flock_app fixtures test_stage1.py`, Flock/replay/backup CLI help, `node --check flock_app/web_assets/app.js`, and `git diff --check` passed.
- Replay interruption coverage caught schema initialization ending an SQLite savepoint; comparison now keeps schema setup outside an atomic measurement savepoint, and an injected mid-run exception leaves no partial run/results.
- Offline network/DNS capture and ten-minute real idle observation remain unverified; this host is not under a controlled offline harness and I did not alter network settings. No live model requests were made by the acceptance run. Runtime locality remains unverified.
- Ten simulated idle minutes passed: 240 pairs of authenticated Jobs/Finish reads (the desk's 2.5-second polling cadence) created no jobs, invoked no job worker and made zero provider calls. This proves the tested desk read path only; it does not prove all-process network silence.
- Unicode Windows data path passed: `py -3 -m flock_app --data-dir %TEMP%\fløck-验证 replay status` initialized and read its SQLite database.
- Dependency check: production CLI and HTTP desk import Python standard-library modules only; there is no requirements file or downloaded weight. Full packaged dependency and model-license inventory is still a release task.

### Local model recovery — Ollama on D: (2026-12-13)
- Root cause was two-part: the existing Ollama launcher did not set `OLLAMA_MODELS`, so the running service exposed an empty model list despite manifests and blobs being present under `D:\OllamaModels`; after correcting the model-store path, Flock's buffered `/api/chat` request still used a three-second header timeout and failed during cold load.
- The launcher at `C:\JamesAI\memory\scripts\Start-Supermemory.ps1` now explicitly sets `OLLAMA_MODELS='D:\OllamaModels'`. A pre-change copy is preserved at `C:\JamesAI\memory\scripts\Start-Supermemory.ps1.pre-flock-model-fix-20261213.bak`. PowerShell parsing passed. No model files were moved or downloaded.
- Updated `flock_app/runner.py` to request Ollama's bounded newline-delimited streaming response, allow up to 180 seconds for chat response headers/model load, poll cancellation while waiting for headers and during streamed reads, close the in-flight loopback connection on cancel, cap response bytes, and require every JSON record to identify the selected model plus a non-empty answer and completion marker. `think:false` avoids an empty user-facing answer from the installed Qwen 3.5 model. Ollama still must be explicitly running; Flock never launches or pulls it.
- Live check passed on Windows: `py -3 -m flock_app ask "Reply with exactly LOCAL_OK." --project model-fix-verify --model qwen3.5:4b --ephemeral` returned `LOCAL_OK`. The API listed `qwen3.5:4b-tools-32k`, `qwen3.5:4b`, and `qwen2.5-coder:7b` from the D: store. The temporary verification listener on port 25435 was stopped; the existing listener on 11434 remains running.
- The product's own `py -3 -m flock_app models` and `doctor` commands now report all three models and `OLLAMA_MODELS=D:\OllamaModels`. Latest live capability sample: Windows 11, Python 3.12.10, 16 logical CPU cores, x86_64 AVX/AVX2/SSE2, 16,087 MiB RAM with 3,989 MiB available, and NVIDIA GeForce RTX 4060 Laptop GPU with 8,188 MiB reported. This matches the target GPU/RAM class; exact MSI Cyborg identity is still unverified, and this is a point-in-time sample.
- Regression checks after the streaming change: `py -3 -m unittest -q test_stage1` — 56 tests, 55 passed, 1 skipped, 0 failures; focused tests pass for streamed chunk accumulation, mandatory model identity, completion validation, and cancellation both between body chunks and while waiting for cold-load headers. Latest full `py -3 -m unittest -q` — 61 tests, 60 passed, 1 skipped, 0 failures. One earlier full-suite attempt hit a transient Windows `ConnectionResetError` in the Tailscale-origin HTTP test; that test passed alone and subsequent full-suite reruns passed. The skip remains unavailable symlink creation. `py -3 -m compileall -q flock_app fixtures test_stage1.py` and `git diff --check` passed.
- Privacy gate remains unverified: a loopback URL and local model name do not prove the Ollama process is offline or non-forwarding. Flock labels this upstream unverified; no offline/network-egress capture was performed. Local inference success is evidence of the selected route responding, not an offline guarantee.
- At the time of the initial recovery, the existing Ollama launcher still bound wildcard and was flagged for a compatibility check. The follow-up test below passed and replaced that setting with loopback-only binding. Flock continues to label runtime locality unverified because a loopback route does not prove process-wide offline behavior.
- Next: continue the remaining Release gates that do not require enabling network exposure, installing services, or downloading model weights. Keep D: as the model store.

### Loopback listener compatibility check (2026-12-15)
- Ubuntu WSL reached a temporary static HTTP fixture served by Python on Windows `127.0.0.1:25435` (`HTTP 200`, body `FLOCK_LOOPBACK_FIXTURE`); `Get-NetTCPConnection` showed the fixture bound only to `127.0.0.1`. The temporary fixture directory and server were removed/stopped after the check. This confirms this host's WSL-to-Windows loopback path without changing firewall rules.
- The existing Supermemory compatibility proxy answered `GET http://127.0.0.1:11435/api/tags` from Ubuntu WSL with `HTTP 200` before and after restart. It forwards to `http://127.0.0.1:11434`.
- Updated `C:\JamesAI\memory\scripts\Start-Supermemory.ps1` to bind a newly started Ollama process to `127.0.0.1:11434`, retaining `OLLAMA_MODELS='D:\OllamaModels'`. Saved the pre-bind launcher to `C:\JamesAI\memory\scripts\Start-Supermemory.ps1.pre-flock-loopback-bind-20261215.bak`. Both PowerShell files parse cleanly.
- Waited until `/api/ps` reported zero loaded models, stopped only the verified Ollama `ollama.exe serve` process, and ran the existing launcher. No firewall or service installation changes were made. The restarted listener now reports only `127.0.0.1:11434`; `GET /api/tags` lists all three D: models and the WSL Supermemory proxy still returns HTTP 200.
- Cold inference after the bind change passed: `py -3 -m flock_app ask "Reply with exactly LOOPBACK_OK." --project loopback-check --model qwen3.5:4b --ephemeral` returned `LOOPBACK_OK`. Flock still labels Ollama locality/retention unverified; this bind and proxy test do not establish OS-level offline behavior.
- This removes the documented cross-device listener exposure from the launcher-created Ollama process on this host. The running server is now loopback-only; no Tailscale, peer route or firewall rule was enabled.

### Current recovery and Windows launch check (2026-12-15)
- The browser reported `ERR_CONNECTION_REFUSED` because the prior desk process had exited. Restarted Flock with `py -3 -m flock_app --data-dir %TEMP%\flock-desk-preview desk --port 8765`; browser login succeeded and the authenticated desk rendered. It is running foreground in the current terminal session. The desk binds only to loopback.
- Current `py -3 -m flock_app doctor`: Windows 11, Python 3.12.10, 16 logical CPU cores, 16,087 MiB total RAM, 2,266 MiB available at observation, RTX 4060 Laptop GPU 8,188 MiB reported; Ollama reachable with three models and `OLLAMA_MODELS=D:\OllamaModels`. Model route locality remains unverified.
- Current `py -3 -m flock_app models`: `qwen3.5:4b-tools-32k`, `qwen3.5:4b`, `qwen2.5-coder:7b`, all reported with local sizes and digests.
- Live ephemeral inference rerun: `py -3 -m flock_app ask "Reply with exactly DESK_RECOVERED_OK." --project recovery-check --model qwen3.5:4b --ephemeral` returned `DESK_RECOVERED_OK`; the CLI explicitly disclosed Ollama retention/locality is unverified. No durable prompt or answer was written by Flock.
- Added `Start-Flock.ps1` as the Windows one-command local desk launcher with a Python 3.11+ check and optional port override. Parser check passed; `Start-Flock.ps1 -Port 8766` started the desk, and HTTP returned 200 with title `Flock desk`. The temporary verification process was stopped; the user-facing desk stays at port 8765.
- Added `DEPENDENCIES.md` to record standard-library-only app dependencies, absent bundled models/runtimes, unverified user-supplied model licences, and local data removal guidance. This inventory does not certify the provenance/licence of installed models.
- `py -3 -m unittest -q`: 61 tests, 60 passed, 1 skipped, 0 failures. The skip is symlink creation unavailable on this host. `git diff --check` passed. The Windows script parser check passed.
- Next: continue the remaining release evidence: controlled offline/DNS observation, idle network capture, low-memory and interrupted-write recovery, and package/uninstall verification. Keep account, peer, private-rendering and cloud integrations disabled until their release gates are met.

### SQLite failure and recovery follow-up (2026-12-15)
- Release testing exposed that `db.connect()` uses SQLite autocommit mode while `create_job()` used only the connection context manager. An injected failure after the job and step writes reproduced a partial intent (job and step persisted, event missing). `create_job()` now uses the explicit `BEGIN IMMEDIATE` transaction helper.
- SQLite can automatically roll back an active transaction after `SQLITE_FULL`; the transaction helper now checks `Connection.in_transaction` before issuing rollback so it preserves the original storage error instead of replacing it with `cannot rollback - no transaction is active`.
- Added a page-limit (`PRAGMA max_page_count`) test that forces a large job insert to fail with `database or disk is full`; after failure, zero job/step/event rows remain and `PRAGMA integrity_check` returns `ok`. A trigger-injected mid-write error now proves all three intent records roll back together.
- Added a subprocess crash test: a child opens a transaction, inserts an uncommitted job intent, exits via `os._exit(23)`, and the parent reopens the database. SQLite recovery leaves zero rows and passes `integrity_check`.
- The repeated intermittent Windows desk-test reset was traced to rejected POST requests leaving a bounded body unread before closing. The server now drains bodies up to 64 KB with a two-second socket timeout before returning the Host/Origin rejection; oversized or partial bodies force connection close. Both affected origin/Host tests pass.
- Low-memory gate check: the llama.cpp launcher is proven not to spawn when available memory is unknown or below the model-size-plus-headroom floor. This is an injected preflight test; actual host memory pressure recovery remains unverified.
- Acceptance: `py -3 -m unittest -q` — 65 tests, 64 passed, 1 skipped, 0 failures. The skip remains unavailable symlink creation. `py -3 -m compileall -q flock_app fixtures test_stage1.py` and `git diff --check` passed.
- Remaining release gates: controlled offline/DNS capture, sustained real idle network observation, physical devices/accessibility, clean-machine packaging and uninstall verification, plus actual low-memory behavior under a supervised resource cap.
- Source-package smoke check: archived committed tree `af2ca91` to a temporary ZIP. It contained 39 entries, including the recovery demo and required top-level docs/launcher, and no `.gguf`, `.safetensors`, SQLite database, `.env`, private-key or certificate file paths; archive size was 128,544 bytes. A tracked-path scan found the same zero forbidden file paths. The temporary archive was removed. This is a source archive inventory, not an installer or full content secret audit.

### Reproducible recovery walkthrough (2026-12-15)
- Added `fixtures/recovery_demo.py` and linked it from README. It creates a temporary SQLite database and spawns two separate Python processes. Process 1 injects a labelled SIMULATED route outage and verifies `waiting_for_model` with the original goal intact; process 2 resumes the same job and verifies the saved result is `done`.
- Observed transcript: `SIMULATED process 1: job 1 saved as waiting_for_model; original goal preserved`; `SIMULATED process 2: resumed job 1 and saved a verified result`; `SIMULATED demo complete; temporary database removed; no model or provider was called`.
- `py -3 fixtures\recovery_demo.py`, `py -3 -m compileall -q flock_app fixtures test_stage1.py`, `node --check flock_app/web_assets/app.js`, and `git diff --check` passed. This is a reproducible fixture demonstration, not a real runtime outage recording.

### Real idle TCP observation (2026-12-15)
- Kept the authenticated local desk open and idle for 120 samples at five-second intervals (approximately ten minutes). Sampled the TCP connection tables for the process trees rooted at the Flock desk listener (`python.exe`, PID 6848) and Ollama listener (`ollama.exe`, PID 38492), including their observed child process `conhost.exe`.
- Result: zero non-loopback TCP endpoints observed in all 120 samples. The desk remained bound to loopback; Ollama was loopback-bound. This is a process-scoped snapshot observation, not a packet capture or proof that no connection attempt occurred between samples.
- DNS/UDP, other system processes, external resolvers, and all-process egress remain unobserved. Offline network and DNS acceptance is still unverified. No firewall, network adapter or Tailscale setting was changed.

### Keyboard-only desk check (2026-12-15)
- On the authenticated local desk, keyboard Tab moved focus to the home link and view buttons; Enter opened Jobs, and Shift+Tab plus Enter returned to Desk. The home view is restored and remains open.
- This verifies the main navigation path with keyboard input on this desktop browser. Screen-reader output, physical mobile devices and assistive-technology use remain unverified.

### Stage 7 Finish card persistence and stdlib-only runtime (2026-12-15)
- Finish-card pin and dismiss state now persists in a singleton SQLite preference row. It stores only an ordinary project name and preference timestamps; no private writing or job identifier is added. Project preference changes use the desk's authenticated session, Host/Origin checks and CSRF token. Pin clears dismissal; dismiss clears a matching pin. A private-only project cannot be pinned or dismissed.
- Added schema migration version 2 and tests for pin persistence across database reconnects, project override, dismissal, restoring by pinning, private-only rejection, and CSRF enforcement on the HTTP route.
- Acceptance: `py -3 -m unittest -q` — 67 tests, 66 passed, 1 skipped, 0 failures. `py -3 -S -m unittest -q` also passed with 67 tests, 66 passed, 1 skipped; `-S` disables site-packages and verifies the suite does not rely on installed third-party packages. The skip remains symlink creation unavailable.
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`, `node --check flock_app/web_assets/app.js`, `git diff --check`, and `py -3 fixtures\recovery_demo.py` passed. The recovery output remained explicitly `SIMULATED`; no model or provider was called.
- The running authenticated desk on port 8765 predates this code change and was left running to preserve the user's open session. Refreshing that process will not load the new API until it is restarted; the test server exercised the new endpoint and persistence behavior.
- Current Stage 7 status: Finish pin/dismiss durability is implemented. Real model A/B measurements remain blocked on verified runtime provenance and a safe, eligible model; task-specific five-minute Finish copy still needs product review. Next: review a task-specific Finish card fixture and record whether the next action is concrete and model-free, then continue the remaining controlled network/physical-device release gates. Keep incomplete gates disabled.

### Stage 7 task-specific Finish review (2026-12-15)
- Added a synthetic Chromatica interruption case with one author-confirmed canon decision and one explicit continuity conflict. Two independently generated cards were byte-for-byte equal as Python values, used no inference, displayed both memory items, and supplied the deterministic next action `In five minutes, review the last saved result and write one specific next action.`
- Revised Stage 7 evidence: `py -3 -m unittest -q` and `py -3 -S -m unittest -q` each ran 68 tests, 67 passed, 1 skipped (symlink creation unavailable). Compileall, JavaScript syntax check, `git diff --check`, and the two-process simulated recovery walkthrough passed.
- Product evidence review: the generic next action is concrete but does not know what action would move a particular story or code task forward. The card correctly shows an approved scene decision and continuity question when present; task-specific action generation remains an improvement. Do not infer author canon or call a model for this card.
- Next: finish release gates requiring a controlled offline/DNS harness and physical accessibility devices only when those environments are available. The extracted-source cleanup action was rejected by the tool policy and its temporary test root is documented above; no alternate deletion mechanism was used. Model A/B and unverified privacy, network and hardware claims remain disabled/unverified.

### Isolated source-package verification (2026-12-15)
- Archived the committed checkout `ef63ed9` with `git archive --format=zip --output <TEMP_ROOT>\FLOCK.zip HEAD` and extracted to `<TEMP_ROOT>\extracted`, where `<TEMP_ROOT>` was `C:\Users\imedt\AppData\Local\Temp\FLOCK-package-verify-6d63bb6b5ce345e0bc3de9be0da3f6cd`. This was a source archive smoke check, not an installer or clean-machine test.
- Archive inventory: 39 entries; required `FLOCK.md`, `BUILD.md`, `README.md`, `Start-Flock.ps1`, `fixtures/recovery_demo.py` and `flock_app/__main__.py` present; no model weights, SQLite databases, `.env`, private-key or certificate file paths found.
- In the extracted directory, `py -3 -m unittest -q` passed: 65 tests, 64 passed, 1 skipped (symlink creation unavailable). `py -3 -m compileall -q flock_app fixtures test_stage1.py` passed. `py -3 fixtures\recovery_demo.py` passed with the recorded two-process `SIMULATED` outage/resume transcript; no model/provider was called.
- Started the extracted `Start-Flock.ps1 -Port 55800` with process-scoped `LOCALAPPDATA`, `TEMP` and `TMP` redirected under `<TEMP_ROOT>`. Port 55800 was dynamically selected as free. The desk returned HTTP 200 with title `Flock desk`, authenticated login succeeded, `/api/jobs` responded, and the isolated database at `<TEMP_ROOT>\isolated-localappdata\Flock\flock.sqlite3` passed `PRAGMA integrity_check` (`ok`). The listener was bound to `127.0.0.1` and was stopped with Ctrl+C; a follow-up port check found no listener.
- Cleanup verification is blocked: the tool policy rejected `Remove-Item -LiteralPath '<exact temporary Flock data path>' -Recurse -Force` as blocked by policy. No alternate shell or deletion route was used. The exact temporary root above remains for manual review/cleanup; no user application data path was targeted. The documented cleanup procedure itself is therefore not verified.
- Still unverified: clean-machine installation, physical phone/tablet and assistive-technology checks, controlled offline/DNS capture, and cleanup execution. No live desk on port 8765, Ollama/Supermemory/WSL configuration, D: models, firewall, adapter, service, account or dependency was changed by this check.
- Next: after the temporary test directory is removed by an allowed cleanup action, continue only the remaining release gates requiring physical devices or controlled network capture; the extracted-source launcher and simulated recovery checks passed on this Windows 11 host.
