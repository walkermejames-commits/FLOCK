# Dependency and model licence inventory

Last checked: 15 December 2026. This inventory describes this source checkout; it is not legal advice.

## Application dependencies

- The `flock_app` CLI, SQLite store, local HTTP desk and tests use Python 3.11+ standard-library modules only.
- No third-party Python packages, Node build, browser runtime, container, model weights or native worker binaries are bundled by this repository.
- Python itself is distributed under the PSF License. See the licence included with the Python installation used to run Flock.
- `flock.py` is the separately maintained experimental seed provided with this project. It is not imported by `flock_app` and retains its separate database. Check its own source and notices before redistributing it.

## Optional runtimes and user-supplied models

- Ollama is an external, separately installed runtime. Flock does not install or update it and does not pull models.
- The local Ollama API's model listing reports names, sizes and digests, but does not establish the model's licence or permitted use. Before using or redistributing any model, identify its exact upstream model card and review its licence, attribution and use restrictions. The local tags `qwen3.5:4b`, `qwen3.5:4b-tools-32k`, and `qwen2.5-coder:7b` are recorded as observed tags only; this file does not certify their provenance or licensing.
- The optional llama.cpp adapter is disabled unless a user explicitly supplies a compatible server binary and GGUF. Neither is bundled. Review the binary's upstream licence and the exact model card/licence before use or redistribution; GGUF metadata and a local digest do not prove usage rights.
- No model or runtime has been approved for private-mode or verified-offline claims. Flock currently labels the Ollama route's locality unverified and keeps sensitive routing blocked.

## Rebuild and removal

There is no dependency installation step. Run from a Python 3.11+ environment with `py -3 -m flock_app --help` on Windows or `python3 -m flock_app --help` on POSIX.

Flock stores its ordinary local database under `%LOCALAPPDATA%\Flock` on Windows or `$XDG_DATA_HOME/flock` (falling back to `~/.local/share/flock`) on POSIX. Back up anything needed, stop all Flock processes, then remove that application data directory to remove ordinary local state. Also remove any separately created backups; backups can retain content after the main database is deleted. This does not delete Ollama models, the experimental seed database, system backups, or OS-managed temporary/crash data.
