"""Command line interface for the recoverable Flock Stage 1 runner."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sqlite3
import sys
import time
from pathlib import Path

from . import __version__
from . import db as store
from . import editing
from .jobs import JobBusy, cancel, run_job
from .runner import ModelError, generate, list_models, simulated_answer


def _database(data_dir: str | None) -> Path:
    root = (Path(data_dir).expanduser() if data_dir else store.default_data_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            root.chmod(0o700)
        except OSError:
            pass
    return root / "flock.sqlite3"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m flock_app", description="Flock local job and project workshop")
    p.add_argument("--data-dir", help="Local application data directory (default: OS application data folder)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Report observed machine/runtime capabilities")
    sub.add_parser("models", help="List installed models reported by the local Ollama endpoint")
    ask = sub.add_parser("ask", help="Create and run a read-only answer job")
    ask.add_argument("goal")
    ask.add_argument("--project", default="default")
    ask.add_argument("--model", required=True, help="Exact installed model name; models are never pulled")
    ask.add_argument("--simulate", action="store_true", help="Use the deterministic SIMULATED fixture; does not call Ollama")
    ask.add_argument("--sensitive", action="store_true", help="Declare sensitive input; blocked until runtime locality is verified")
    ask.add_argument("--ephemeral", action="store_true", help="Keep job content in RAM only; no crash recovery")
    sub.add_parser("jobs", help="List recent jobs")
    show = sub.add_parser("show", help="Show a job and its events")
    show.add_argument("id", type=int)
    can = sub.add_parser("cancel", help="Cancel a queued or running job")
    can.add_argument("id", type=int)
    res = sub.add_parser("resume", help="Resume an unfinished job")
    res.add_argument("id", type=int)
    ins = sub.add_parser("inspect", help="Read a bounded slice of a project file")
    ins.add_argument("--root", required=True)
    ins.add_argument("--path", required=True)
    ins.add_argument("--start", type=int, default=1)
    ins.add_argument("--lines", type=int, default=200)
    sea = sub.add_parser("search", help="Project-scoped plain-text search")
    sea.add_argument("query")
    sea.add_argument("--root", required=True)
    sym = sub.add_parser("symbols", help="List Python definitions using the AST")
    sym.add_argument("--root", required=True)
    sym.add_argument("--path", required=True)
    prop = sub.add_parser("propose", help="Create a staged exact-text proposal from a JSON action")
    prop.add_argument("--root", required=True)
    prop.add_argument("--project", required=True)
    prop.add_argument("action_file")
    apply_parser = sub.add_parser("apply", help="Apply a proposal with its exact approval digest")
    apply_parser.add_argument("--root", required=True)
    apply_parser.add_argument("--project", required=True)
    apply_parser.add_argument("proposal_id")
    apply_parser.add_argument("approval")
    undo_parser = sub.add_parser("undo", help="Undo an applied proposal if the file hash is unchanged")
    undo_parser.add_argument("proposal_id")
    sub.add_parser("recover", help="Reconcile interrupted exact-patch journals")
    return p


def _models() -> int:
    try:
        models = list_models()
    except (ModelError, OSError, TimeoutError) as exc:
        print(f"Ollama model discovery unavailable: {exc}", file=sys.stderr)
        return 2
    print("Route: local Ollama endpoint at 127.0.0.1:11434 (upstream locality unverified)")
    if not models:
        print("No installed local models reported. Flock will not download or pull models.")
        return 0
    for model in models:
        size = f"{model.size:,} bytes" if model.size is not None else "size unknown"
        digest = f"; digest {model.digest[:12]}" if model.digest else ""
        print(f"{model.name}\t{size}{digest}")
    return 0


def _doctor() -> int:
    print(f"Flock {__version__} | Python {platform.python_version()} | {platform.system()} {platform.release()}")
    print(f"CPU cores: {os.cpu_count() if os.cpu_count() is not None else 'unknown'}")
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", wintypes.DWORD), ("memory_load", wintypes.DWORD), ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong), ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong), ("avail_extended", ctypes.c_ulonglong)]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                print(f"RAM total: {status.total_phys // (1024**2)} MiB; available: {status.avail_phys // (1024**2)} MiB")
            else:
                print("RAM: unknown (Windows query failed)")
        else:
            values = {}
            with open("/proc/meminfo", encoding="ascii") as stream:
                for line in stream:
                    if line.startswith(("MemTotal:", "MemAvailable:")):
                        key, value, *_ = line.split()
                        values[key] = int(value) // 1024
            print(f"RAM total: {values.get('MemTotal', 'unknown')} MiB; available: {values.get('MemAvailable', 'unknown')} MiB")
    except (OSError, ValueError, AttributeError):
        print("RAM: unknown (non-elevated query unavailable)")
    print("GPU: unknown (not measured by Stage 1)")
    print(f"Ollama model directory environment: {os.environ.get('OLLAMA_MODELS', 'unknown')}")
    try:
        models = list_models()
        print(f"Ollama API: reachable; {len(models)} model(s) reported; locality unverified")
    except (ModelError, OSError, TimeoutError) as exc:
        print(f"Ollama API: unavailable ({exc})")
    return 0


def _job_view(db: sqlite3.Connection, row: sqlite3.Row, include_content: bool = True) -> None:
    print(f"Job {row['id']} | {row['state']} | project={row['project']} | model={row['model']} | route={row['route']}")
    print(f"Revision {row['revision']} | created={time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['created_at']))}")
    policy = json.loads(row["policy_snapshot"])
    print(f"Policy: destination={policy.get('destination')}; spend=${policy.get('spend_limit')}; runtime_locality={policy.get('runtime_locality')}")
    if row["reason"]:
        print(f"Waiting reason: {row['reason']}\nNext action: {row['next_action']}")
    if include_content:
        print(f"Goal: {row['goal']}")
        if row["result"] is not None:
            print(f"Answer:\n{row['result']}")
    for e in db.execute("SELECT sequence,kind,safe_summary,time FROM events WHERE job=? ORDER BY sequence", (row["id"],)):
        print(f"  [{e['sequence']}] {e['kind']} | {e['safe_summary']}")


def _ask(a: argparse.Namespace, path: Path) -> int:
    if a.sensitive and not (a.simulate and a.ephemeral):
        print("Blocked: this Ollama route is loopback but its upstream locality is unverified. Sensitive jobs require a verified offline runtime.", file=sys.stderr)
        return 3
    if a.ephemeral:
        print("EPHEMERAL: Flock keeps content in this process only; no durable transcript or crash recovery. Ollama may keep its own records; locality and retention are unverified.")
        try:
            if a.simulate:
                print("SIMULATED | no model call")
                print(simulated_answer(a.goal))
            else:
                print("Ollama loopback selected | upstream locality unverified")
                print(generate(a.goal, a.model))
            return 0
        except (ModelError, ValueError) as exc:
            print(f"Ephemeral request did not complete: {exc}", file=sys.stderr)
            return 2
    db = store.connect(path)
    try:
        job = store.create_job(db, a.project, a.goal, a.model, a.simulate)
    finally:
        db.close()
    print(f"Job {job} created. {'SIMULATED; no model call.' if a.simulate else 'Ollama loopback selected; upstream locality and runtime retention are unverified.'}")
    try:
        answer = run_job(path, job)
        if answer is not None:
            print(answer)
        else:
            print(f"Job {job} result was fenced off; inspect it with show {job}.", file=sys.stderr)
            return 2
    except (ModelError, JobBusy, ValueError) as exc:
        print(f"Job {job} is not complete: {exc}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "doctor":
        return _doctor()
    if args.command == "models":
        return _models()
    if args.command in {"inspect", "search", "symbols", "propose", "apply", "undo", "recover"}:
        state_dir = Path(args.data_dir).expanduser() if args.data_dir else store.default_data_dir()
        try:
            if args.command == "inspect":
                print(json.dumps(editing.inspect(args.root, args.path, args.start, args.lines), ensure_ascii=False, indent=2))
            elif args.command == "search":
                print(json.dumps(editing.search(args.root, args.query), ensure_ascii=False, indent=2))
            elif args.command == "symbols":
                print(json.dumps(editing.symbols(args.root, args.path), ensure_ascii=False, indent=2))
            elif args.command == "propose":
                raw = Path(args.action_file).read_text(encoding="utf-8")
                print(json.dumps(editing.propose(args.root, args.project, raw, state_dir), ensure_ascii=False, indent=2))
            elif args.command == "apply":
                print(json.dumps(editing.apply(args.root, args.project, args.proposal_id, args.approval, state_dir), indent=2))
            elif args.command == "undo":
                print(editing.undo(args.proposal_id, state_dir))
            else:
                results = editing.recover(state_dir)
                print("\n".join(results) if results else "No interrupted apply journals.")
            return 0
        except (editing.EditError, OSError, UnicodeError, ValueError) as exc:
            print(f"Edit operation stopped: {exc}", file=sys.stderr)
            return 2
    path = _database(args.data_dir)
    if args.command == "ask":
        return _ask(args, path)
    db = store.connect(path)
    try:
        if args.command == "jobs":
            rows = db.execute("SELECT id,project,state,model,route,created_at,goal FROM jobs ORDER BY id DESC LIMIT 100").fetchall()
            if not rows:
                print("No jobs.")
            for row in rows:
                print(f"{row['id']}\t{row['state']}\t{row['project']}\t{row['model']}\t{row['route']}\t{row['goal'][:80]}")
        elif args.command == "show":
            row = db.execute("SELECT * FROM jobs WHERE id=?", (args.id,)).fetchone()
            if row is None:
                print(f"Unknown job {args.id}", file=sys.stderr)
                return 2
            _job_view(db, row)
        elif args.command == "cancel":
            print(cancel(path, args.id))
        elif args.command == "resume":
            row = db.execute("SELECT state FROM jobs WHERE id=?", (args.id,)).fetchone()
            if row is None:
                print(f"Unknown job {args.id}", file=sys.stderr)
                return 2
            if row[0] == "done":
                print("Already done; no new model call.")
                _job_view(db, db.execute("SELECT * FROM jobs WHERE id=?", (args.id,)).fetchone())
                return 0
            if row[0] == "cancelled":
                print("Cancelled jobs cannot be resumed.", file=sys.stderr)
                return 2
        else:
            return 2
    finally:
        db.close()
    if args.command == "resume":
        try:
            answer = run_job(path, args.id)
            if answer is not None:
                print(answer)
                return 0
            print("Result was fenced off; inspect the job before retrying.", file=sys.stderr)
        except (ModelError, JobBusy, ValueError) as exc:
            print(f"Job {args.id} is not complete: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
