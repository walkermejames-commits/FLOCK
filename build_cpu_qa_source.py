"""Build a versioned, deterministic source-only FLOCK CPU QA archive."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


FILES = [
    "DEPENDENCIES.md",
    "fixtures/admission_harness.py",
    "fixtures/chromatica/canon.md",
    "fixtures/chromatica/draft.md",
    "fixtures/fake_model_server.py",
    "fixtures/offline_kit.py",
    "fixtures/recovery_demo.py",
    "fixtures/timeout_bug.py",
    "fixtures/timeout_fixed.py",
    "FLOCK-Desk-CPU-QA-v0.1.md",
    "FLOCK.md",
    "flock.py",
    "flock_app/__init__.py",
    "flock_app/__main__.py",
    "flock_app/admission.py",
    "flock_app/agent.py",
    "flock_app/backups.py",
    "flock_app/cli.py",
    "flock_app/connections.py",
    "flock_app/db.py",
    "flock_app/editing.py",
    "flock_app/finish.py",
    "flock_app/jobs.py",
    "flock_app/llama_cpp.py",
    "flock_app/memory.py",
    "flock_app/personas.py",
    "flock_app/replay.py",
    "flock_app/runner.py",
    "flock_app/studio.py",
    "flock_app/web.py",
    "flock_app/web_assets/app.css",
    "flock_app/web_assets/app.js",
    "flock_app/web_assets/index.html",
    "flock_app/workers.py",
    "README.md",
    "Start-Flock.ps1",
    "START.txt",
    "test_seed.py",
    "test_stage1.py",
    "validate_desk_cpu.py"
]


def build(root: Path, archive: Path) -> str:
    root = root.resolve(strict=True)
    archive = archive.resolve()
    if archive.is_relative_to(root):
        raise ValueError("Write the QA archive outside the source tree")
    payloads = {}
    for name in FILES:
        p = root / name
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            raise ValueError(f"Missing or unsafe allowlisted file: {name}")
        payloads[name] = p.read_bytes()
    items = {name: hashlib.sha256(data).hexdigest() for name,data in payloads.items()}
    manifest = {"version":"0.1", "kind":"review-only source", "included_files":items,
                "no_binaries_or_weights":True}
    with zipfile.ZipFile(archive,"x") as z:
        for name,data in (list(payloads.items()) +
                          [("KIT-MANIFEST.json",json.dumps(manifest,sort_keys=True,indent=2).encode())]):
            item = zipfile.ZipInfo(name,(2026,12,20,0,0,0))
            item.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(item,data)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None or set(z.namelist()) != {*items,"KIT-MANIFEST.json"}:
            raise RuntimeError("Archive verification failed")
        for name,digest in items.items():
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise RuntimeError(f"Archive entry changed: {name}")
    return hashlib.sha256(archive.read_bytes()).hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path, help="New source zip outside checkout")
    args = ap.parse_args()
    print(build(Path(__file__).resolve().parent, args.archive))
