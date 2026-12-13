# Flock

Flock is a local agent workshop. This checkout has the Stage 1 durable answer-job runner and a partial Stage 2 inspection and patch-approval workflow. Remaining implementation status and evidence are tracked in `BUILD.md`.

## Requirements

- Python 3.11 or newer. The CLI and test suite use only the Python standard library.
- Optional: Ollama with an already installed model. No model is pulled automatically.

Application data is kept in `%LOCALAPPDATA%\Flock\flock.sqlite3` on Windows and `$XDG_DATA_HOME/flock/flock.sqlite3` (or `~/.local/share/flock/flock.sqlite3`) on Linux. Use `--data-dir` to choose another local disk directory. Do not place the live SQLite database on a network share.

## Quick start

Windows PowerShell:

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
```

To test plumbing without making a model call, use `ask "fixture" --model fixture --simulate`. The result is explicitly marked `SIMULATED`. `--ephemeral` keeps prompt and answer in process memory and forfeits crash recovery. Ollama on loopback is labelled upstream-unverified; Ollama may keep its own records. Use `--sensitive` only with the simulated ephemeral fixture until a runtime can prove offline operation.

Ollama runs from its existing configuration. Set `OLLAMA_MODELS` before starting Ollama if model files are on another drive. Flock never changes that setting, downloads weights, inherits proxies, follows redirects, or sends prompts anywhere except the fixed loopback Ollama address.

Stage 2 offers bounded project inspection, search and Python AST symbol lookup. Exact patch actions are staged under the Flock application data directory and require the proposal's approval digest before apply. Only the bundled `retry_count: 3 -> 0` JSON fixture has an independent validator; other files are marked for manual review. No arbitrary project tests or shell commands are run. Applied changes have a hash-checked backup, journal, recovery and undo path.

## Seed

`flock.py` is the supplied experimental text-only seed. It remains separate and runnable; its database is separate from the production package. Do not use it for private writing.
