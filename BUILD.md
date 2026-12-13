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
| 1: durable answer jobs | Implemented; runtime evidence partial | 13 Stage 1 tests pass (including the supplied seed tests). Deterministic simulated job completed and persisted through `queued -> running -> verifying -> done`. Real model answer blocked by the running Ollama server reporting no models. |
| 2: bounded inspect/propose/apply | Partial; fixture path implemented | Project search/slices, Python AST symbols, exact replacement action validation, staging, approval digest, safe apply, backup journal, recovery, guarded undo, retry_count fixture validator, and timeout behavior fixture added. See limitations below. |
| 3–7 | Not started | Continue in specification order. |

## Stage 1 acceptance checks

- Python 3.12.10 available via Python Software Foundation installer; verify new shell PATH below.
- `py -3 -m unittest -v`: 18 tests, 17 passed, 0 failed, 1 skipped (Python 3.12.10; includes 3 supplied seed tests).
- `py -3 -m compileall -q flock_app fixtures test_stage1.py`: passed.
- `doctor`: Windows 11; 16 CPU cores; RAM observed 16,087 MiB total / 1,133 MiB available on the latest check (recent samples ranged 1,133–2,036 MiB); GPU unknown. This is a live snapshot, not a sustained benchmark.
- Simulated transcript: `ask` created job 1; output explicitly said `SIMULATED; no model call`; `jobs` showed `done`; `show 1` showed the four states `queued`, `running`, `verifying`, `done` and the saved fixture answer. The demo database is under the OS temp directory, not the application data directory.
- Tests cover duplicate concurrent claim, saved completion/no re-call (process-restart equivalent), cancellation fencing, cancellation between response chunks, malformed JSON, model identity and completion checks, server outage, mid-stream failure/retry, 429 Retry-After parking and cooldown using an injected clock, and expired-lease reclaim with a new fence.
- Runtime locality remains unverified. Sensitive persistent jobs are blocked; the only sensitive fixture path is simulated and ephemeral.
- No actual Ollama inference has run. Doctor measured 1.1 GiB RAM available at the latest check, and the active Ollama API reported no models. Existing D: manifests were not moved or modified. Starting/restarting the runtime or loading a multi-gigabyte model under this memory pressure was not attempted.
- The seed and new package tests passed, but complete process-kill and real network mid-stream tests remain unverified; current recovery tests simulate those outcomes.

## Stage 2 acceptance checks

- The suite has five Stage 2 tests: validator rejects `false` and unrelated edits, staged preview leaves the original unchanged, apply plus byte-for-byte undo, stale approval refusal, and timeout fixture behavior for 0, `None`, and 5.
- One symlink test was skipped because symlink creation is unavailable in this environment. Traversal rejection passed.
- Generic exact-text proposals are staged and marked for manual review. The independent retry-count validator applies only when its fixture precondition is present.
- Still incomplete: disposable repository copies, call/caller ranking, persisted loop budgets, model-driven plan/inspect loop, fully race-free handle-based apply for junction swaps, crash injection for every journal boundary, and a separately isolated fixture runner. The bundled timeout fixture ran only as trusted project test code. No arbitrary project test runner is exposed.

## Next commands

From a fresh PowerShell session:

```powershell
cd C:\Users\imedt\Flock
py -3 --version
py -3 -m unittest -v
py -3 -m flock_app doctor
py -3 -m flock_app models
```

The active Ollama service still reports no models even though D: contains model manifests. If the user is ready to interrupt the current Ollama process, start it with `OLLAMA_MODELS=D:\OllamaModels` and rerun `py -3 -m flock_app models`. Do not move or pull models. Continue the remaining Stage 2 loop, budgets and isolated validation, then proceed to Stage 3.
