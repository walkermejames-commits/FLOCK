# Dependency and model licence inventory

Last checked: 15 December 2026. This inventory describes this source checkout and observed local model tags; it is not legal advice.

## Application dependencies

- The `flock_app` CLI, SQLite store, local HTTP desk and tests use Python 3.11+ standard-library modules only.
- No third-party Python packages, Node build, browser runtime, container, model weights or native worker binaries are bundled by this repository.
- Python itself is distributed under the PSF License. See the licence included with the Python installation used to run Flock.
- `flock.py` is the separately maintained experimental seed provided with this project. It is not imported by `flock_app` and retains its separate database. Check its own source and notices before redistributing it.

## Optional runtimes and user-supplied models

- Ollama is an external, separately installed runtime. Flock does not install or update it and does not pull models.
- The local Ollama API's model listing reports names, sizes and digests. `ollama show --license` returned Apache License 2.0 text for the three installed Qwen tags. Official model cards also identify Apache 2.0 for [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) and [Qwen2.5-Coder-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct).
- `qwen2.5-coder:7b` has local digest prefix `dae161e27b0e`, matching the published Ollama tag prefix; the official Ollama [tag listing](https://registry.ollama.com/library/qwen2.5-coder/tags) and Qwen model card support that mapping. The downloaded artifact's full upstream manifest hash and conversion chain were not independently reproduced, so retain the local digest in task records.
- `qwen3.5:4b` and `qwen3.5:4b-tools-32k` return the Apache 2.0 license text locally. The official [Qwen3.5-4B card](https://huggingface.co/Qwen/Qwen3.5-4B) lists Apache 2.0. The local `qwen3.5:4b` digest prefix differs from the currently published Ollama tag prefix; the `tools-32k` tag is a local 32K-context variant with the same local weight-layer references shown by `ollama show --modelfile`. Their exact registry ancestry is therefore unverified. Do not redistribute these installed artifacts based only on their tag names.
- The optional llama.cpp adapter is disabled unless a user explicitly supplies a compatible server binary and GGUF. Neither is bundled. Review the binary's upstream licence and the exact model card/licence before use or redistribution; GGUF metadata and a local digest do not prove usage rights.
- No model or runtime has been approved for private-mode or verified-offline claims. Flock currently labels the Ollama route's locality unverified and keeps sensitive routing blocked.

## Rebuild and removal

There is no dependency installation step. Run from a Python 3.11+ environment with `py -3 -m flock_app --help` on Windows or `python3 -m flock_app --help` on POSIX.

Flock stores its ordinary local database under `%LOCALAPPDATA%\Flock` on Windows or `$XDG_DATA_HOME/flock` (falling back to `~/.local/share/flock`) on POSIX. Back up anything needed, stop all Flock processes, then remove that application data directory to remove ordinary local state. Also remove any separately created backups; backups can retain content after the main database is deleted. This does not delete Ollama models, the experimental seed database, system backups, or OS-managed temporary/crash data.
