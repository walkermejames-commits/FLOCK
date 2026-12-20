"""Command line interface for the recoverable Flock Stage 1 runner."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sqlite3
import sys
import time
import shutil
import subprocess
from pathlib import Path

from . import __version__
from . import agent as edit_agent
from . import db as store
from . import editing
from . import memory
from . import llama_cpp
from . import studio
from . import connections
from . import replay
from . import backups
from . import web, phone_bridge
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
    phone = sub.add_parser("phone", help="Closed phone bridge review and capability status")
    phone.add_argument("phone_command", choices=("status", "review", "voice-status"))
    sub.add_parser("doctor", help="Report observed machine/runtime capabilities")
    sub.add_parser("models", help="List installed local models reported by the selected gateway")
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
    edit_start = sub.add_parser("edit-start", help="Start a bounded plan/inspect/propose run in a disposable project copy")
    edit_start.add_argument("--root", required=True)
    edit_start.add_argument("--project", required=True)
    edit_start.add_argument("--goal", required=True)
    edit_start.add_argument("--model", required=True)
    edit_start.add_argument("--simulate", action="store_true", help="Use the explicit deterministic retry_count fixture")
    edit_resume = sub.add_parser("edit-resume", help="Resume a paused bounded edit run")
    edit_resume.add_argument("run_id")
    edit_show = sub.add_parser("edit-show", help="Show a saved edit run and its evidence")
    edit_show.add_argument("run_id")
    mem = sub.add_parser("memory", help="Manage project-scoped, cited memory")
    mem_sub = mem.add_subparsers(dest="memory_command", required=True)
    mem_add = mem_sub.add_parser("add", help="Add a suggestion or source observation")
    mem_add.add_argument("project")
    mem_add.add_argument("content")
    mem_add.add_argument("--kind", default="claim", choices=sorted(memory.KINDS))
    mem_add.add_argument("--status", default="suggestion", choices=["suggestion", "source_observation", "conflict"])
    mem_add.add_argument("--scope", default="project")
    mem_add.add_argument("--sensitivity", default="ordinary", choices=sorted(memory.SENSITIVITIES))
    mem_add.add_argument("--source")
    mem_add.add_argument("--quote")
    mem_search = mem_sub.add_parser("search", help="Search one project and visibility class")
    mem_search.add_argument("project")
    mem_search.add_argument("query")
    mem_search.add_argument("--visibility", default="ordinary", choices=sorted(memory.SENSITIVITIES))
    mem_search.add_argument("--limit", type=int, default=10)
    mem_inspect = mem_sub.add_parser("inspect", help="Inspect a visible memory node")
    mem_inspect.add_argument("project")
    mem_inspect.add_argument("node_id")
    mem_inspect.add_argument("--visibility", default="ordinary", choices=sorted(memory.SENSITIVITIES))
    mem_confirm = mem_sub.add_parser("confirm", help="Promote a claim with explicit author confirmation")
    mem_confirm.add_argument("project")
    mem_confirm.add_argument("node_id")
    mem_correct = mem_sub.add_parser("correct", help="Supersede a claim and add a linked correction")
    mem_correct.add_argument("project")
    mem_correct.add_argument("node_id")
    mem_correct.add_argument("content")
    mem_forget = mem_sub.add_parser("forget", help="Delete a node and its derived index entry")
    mem_forget.add_argument("project")
    mem_forget.add_argument("node_id")
    mem_export = mem_sub.add_parser("export", help="Export one project as JSON")
    mem_export.add_argument("project")
    mem_rebuild = mem_sub.add_parser("rebuild", help="Revalidate citations and rebuild search index")
    mem_rebuild.add_argument("project")
    mem_link = mem_sub.add_parser("link", help="Add a directed relationship within one project")
    mem_link.add_argument("project")
    mem_link.add_argument("source_id")
    mem_link.add_argument("target_id")
    mem_link.add_argument("relation")
    mem_context = mem_sub.add_parser("context", help="Build a budgeted context receipt")
    mem_context.add_argument("project")
    mem_context.add_argument("query")
    mem_context.add_argument("--visibility", default="ordinary", choices=sorted(memory.SENSITIVITIES))
    mem_context.add_argument("--tokens", type=int, default=3000)
    mem_graph = mem_sub.add_parser("graph", help="Expand visible project links by at most two hops")
    mem_graph.add_argument("project")
    mem_graph.add_argument("node_id")
    mem_graph.add_argument("--visibility", default="ordinary", choices=sorted(memory.SENSITIVITIES))
    llama = sub.add_parser("llama", help="Inspect explicitly selected local llama.cpp files")
    llama_sub = llama.add_subparsers(dest="llama_command", required=True)
    runtime_inspect = llama_sub.add_parser("inspect-runtime", help="Inspect binary architecture and CPU ISA without running it")
    runtime_inspect.add_argument("--binary", required=True)
    runtime_inspect.add_argument("--required-isa", choices=sorted(llama_cpp.SUPPORTED_ISA))
    model_inspect = llama_sub.add_parser("inspect-gguf", help="Inspect an existing GGUF header and digest")
    model_inspect.add_argument("--model", required=True)
    model_inspect.add_argument("--available-mib", type=int)
    studio_cmd = sub.add_parser("studio", help="Inspect the fail-closed Private Studio state")
    studio_sub = studio_cmd.add_subparsers(dest="studio_command", required=True)
    studio_sub.add_parser("preflight", help="Show actual private-render controls checked by this build")
    desk = sub.add_parser("desk", help="Run the optional authenticated loopback web desk")
    desk.add_argument("--port", type=int, default=8765)
    desk.add_argument("--tailscale-host", help="Accept one named .ts.net HTTPS origin behind a separately enabled Tailscale Serve proxy")
    sub.add_parser("connections", help="Show provider routes and current spend eligibility")
    replay_cmd = sub.add_parser("replay", help="Manage opt-in local replay evidence and adoption")
    replay_sub = replay_cmd.add_subparsers(dest="replay_command", required=True)
    replay_sub.add_parser("status", help="Show replay cases and active rule label")
    replay_compare = replay_sub.add_parser("compare", help="Score pre-collected outputs on opted-in held-out cases")
    replay_compare.add_argument("--label", required=True)
    replay_compare.add_argument("--baseline-label", required=True)
    replay_compare.add_argument("--results", required=True, help="Local JSON file with baseline/candidate measurement arrays in held-out case order")
    replay_local = replay_sub.add_parser("compare-local", help="Compare two exact installed Ollama models on two held-out cases (four bounded calls)")
    replay_local.add_argument("--label", required=True)
    replay_local.add_argument("--baseline-label", required=True)
    replay_local.add_argument("--baseline-model", required=True)
    replay_local.add_argument("--candidate-model", required=True)
    replay_add = replay_sub.add_parser("add-case", help="Import one sanitized replay case with explicit opt-in")
    replay_add.add_argument("case_file")
    replay_add.add_argument("--opt-in", action="store_true", required=True)
    replay_adopt = replay_sub.add_parser("adopt", help="Adopt a measured winning run after review")
    replay_adopt.add_argument("run_id")
    replay_adopt.add_argument("--approve", action="store_true", required=True)
    replay_sub.add_parser("rollback", help="Roll back the active replay rule")
    backup_cmd = sub.add_parser("backup", help="Create, verify or restore a local SQLite snapshot")
    backup_sub = backup_cmd.add_subparsers(dest="backup_command", required=True)
    backup_create = backup_sub.add_parser("create", help="Create a new consistent local backup")
    backup_create.add_argument("destination")
    backup_verify = backup_sub.add_parser("verify", help="Check integrity and digest of a backup")
    backup_verify.add_argument("path")
    backup_restore = backup_sub.add_parser("restore", help="Restore a digest-confirmed backup after stopping Flock")
    backup_restore.add_argument("path")
    backup_restore.add_argument("--confirm-sha256", required=True)
    backup_restore.add_argument("--app-stopped", action="store_true", required=True)
    llama_serve = llama_sub.add_parser("serve", help="Run one selected GGUF as a foreground CPU-only loopback worker")
    llama_serve.add_argument("--binary", required=True)
    llama_serve.add_argument("--model", required=True)
    llama_serve.add_argument("--required-isa", required=True, choices=sorted(llama_cpp.SUPPORTED_ISA))
    llama_serve.add_argument("--threads", type=int, required=True)
    llama_serve.add_argument("--context", type=int, default=4096)
    llama_serve.add_argument("--port", type=int, default=8080)
    return p


def _models() -> int:
    try:
        models = list_models()
    except (ModelError, OSError, TimeoutError) as exc:
        print(f"Local model discovery unavailable: {exc}", file=sys.stderr)
        return 2
    print("Route: caller-scoped MSI Control Tower bridge at 127.0.0.1:8750 (upstream locality and retention unverified)")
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
    print(f"CPU architecture: {llama_cpp.host_architecture()} | ISA: {json.dumps(llama_cpp.cpu_features(), sort_keys=True)}")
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
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            result = subprocess.run([nvidia, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader"], capture_output=True, text=True, timeout=3, check=True)
            print(f"NVIDIA GPU: {result.stdout.strip() or 'unknown'}")
        except (OSError, subprocess.SubprocessError):
            print("NVIDIA GPU: unknown (query unavailable)")
    else:
        print("GPU: unknown (no supported non-elevated query found)")
    print("Model backend: MSI Control Tower bridge only; raw Ollama generation is disabled for FLOCK jobs")
    print(f"Ollama model directory environment: {os.environ.get('OLLAMA_MODELS', 'unknown')}")
    try:
        models = list_models()
        print(f"Local model gateway: reachable; {len(models)} installed model(s) reported; upstream locality and retention unverified")
    except (ModelError, OSError, TimeoutError) as exc:
        print(f"Local model gateway: unavailable ({exc})")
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
        print("Blocked: the local model route is loopback, but upstream locality and retention are unverified. Sensitive jobs require a verified offline runtime.", file=sys.stderr)
        return 3
    if a.ephemeral:
        print("EPHEMERAL: Flock keeps content in this process only; no durable transcript or crash recovery. Ollama may keep its own records; locality and retention are unverified.")
        try:
            if a.simulate:
                print("SIMULATED | no model call")
                print(simulated_answer(a.goal))
            else:
                print("Local model gateway selected | upstream locality and retention unverified")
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
    print(f"Job {job} created. {'SIMULATED; no model call.' if a.simulate else 'Local model gateway selected; upstream locality and runtime retention are unverified.'}")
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
    if args.command == "phone":
        action = {"status": phone_bridge.status, "review": phone_bridge.review, "voice-status": phone_bridge.voice_status}
        print(json.dumps(action[args.phone_command](), indent=2))
        return 0
    if args.command == "doctor":
        return _doctor()
    if args.command == "models":
        return _models()
    if args.command == "connections":
        print(json.dumps([{
            "provider": card.provider.value,
            "state": card.state.value,
            "account_alias": card.account_alias,
            "destination": card.destination,
            "route": card.route,
            "next_action": card.next_action,
            "automated_inference": card.automated_inference,
            "spend_eligible": card.spend_eligible,
        } for card in connections.ConnectionDesk().cards()], ensure_ascii=False, indent=2))
        return 0
    if args.command == "replay":
        path = _database(args.data_dir)
        con = store.connect(path)
        try:
            replay.ensure_schema(con)
            if args.replay_command == "status":
                active = con.execute("SELECT label FROM replay_active WHERE singleton=1").fetchone()[0]
                cases = con.execute("SELECT COUNT(*) total,COALESCE(SUM(held_out),0) held_out FROM replay_cases WHERE visibility='ordinary' AND opted_in=1").fetchone()
                print(json.dumps({"active_label": active, "opt_in_cases": cases[0], "held_out_cases": cases[1], "private_cases": 0}, indent=2))
            elif args.replay_command == "compare":
                held_out = con.execute("SELECT case_id FROM replay_cases WHERE opted_in=1 AND visibility='ordinary' AND held_out=1 ORDER BY case_id").fetchall()
                data = json.loads(Path(args.results).read_text(encoding="utf-8"))
                if not isinstance(data, dict) or set(data) != {"baseline", "candidate"} or any(not isinstance(data[arm], list) or len(data[arm]) != len(held_out) for arm in ("baseline", "candidate")):
                    raise replay.ReplayError("Results must contain one baseline and candidate measurement per held-out case, in case-id order")
                arms = {}
                for arm in ("baseline", "candidate"):
                    arms[arm] = []
                    for item in data[arm]:
                        if not isinstance(item, dict) or not isinstance(item.get("output"), str):
                            raise replay.ReplayError("Each measurement needs text output and optional numeric counters")
                        arms[arm].append(replay.Measurement(item["output"], int(item.get("tool_calls", 0)), int(item.get("latency_ms", 0)), item.get("peak_memory_bytes"), int(item.get("failed_attempts", 0))))
                cursors = {arm: 0 for arm in arms}
                def runner(arm: str):
                    def next_measurement(_input: str) -> replay.Measurement:
                        index = cursors[arm]
                        cursors[arm] += 1
                        return arms[arm][index]
                    return next_measurement
                result = replay.compare(con, args.label, args.baseline_label, runner("baseline"), runner("candidate"))
                print(json.dumps(result, ensure_ascii=False, indent=2))
            elif args.replay_command == "compare-local":
                if args.baseline_model == args.candidate_model:
                    raise replay.ReplayError("Choose two different exact models")
                held_out = con.execute("SELECT case_id,input_text FROM replay_cases WHERE opted_in=1 AND visibility='ordinary' AND held_out=1 ORDER BY case_id").fetchall()
                if len(held_out) != 2:
                    raise replay.ReplayError("Local comparison requires exactly two opted-in held-out cases; this counterbalances order and caps the run at four model calls")
                if any(len(case["input_text"]) > 10_000 for case in held_out):
                    raise replay.ReplayError("Held-out case exceeds the local model prompt limit")
                installed = {model.name: model for model in list_models()}
                if args.baseline_model not in installed or args.candidate_model not in installed:
                    raise replay.ReplayError("Both exact models must already be installed on the configured local Ollama route; Flock never pulls models")
                metadata = {
                    "baseline": {"name": args.baseline_model, "digest": installed[args.baseline_model].digest, "size_bytes": installed[args.baseline_model].size},
                    "candidate": {"name": args.candidate_model, "digest": installed[args.candidate_model].digest, "size_bytes": installed[args.candidate_model].size},
                    "runtime": "Ollama via JamesAI Control Tower",
                    "runtime_build": "unknown",
                    "route": "127.0.0.1:8750/api/flock/jobs",
                    "locality": "unverified",
                    "retention": "unverified",
                    "context_tokens": 4096,
                    "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
                def local_model(model_name: str):
                    def measure(input_text: str) -> replay.Measurement:
                        started = time.perf_counter()
                        output = generate(input_text, model_name)
                        latency_ms = int((time.perf_counter() - started) * 1000)
                        return replay.Measurement(output=output, tool_calls=0, latency_ms=latency_ms, peak_memory_bytes=None, failed_attempts=0)
                    return measure
                result = replay.compare(con, f"{args.label} [{args.candidate_model}]", f"{args.baseline_label} [{args.baseline_model}]", local_model(args.baseline_model), local_model(args.candidate_model), counterbalance=True, model_metadata=metadata)
                result["baseline_model"] = args.baseline_model
                result["candidate_model"] = args.candidate_model
                result["route"] = "Caller-scoped MSI Control Tower bridge -> local Ollama; upstream locality and retention unverified"
                result["inference_calls"] = 4
                result["call_order"] = "baseline, candidate on case 1; candidate, baseline on case 2"
                result["automatic_adoption"] = False
                print(json.dumps(result, ensure_ascii=False, indent=2))
            elif args.replay_command == "add-case":
                data = json.loads(Path(args.case_file).read_text(encoding="utf-8"))
                case = replay.Case(case_id=data["case_id"], task_type=data["task_type"], input_text=data["input_text"], expected_output=data["expected_output"], opted_in=True, visibility=data.get("visibility", "ordinary"), private=bool(data.get("private", False)), held_out=bool(data.get("held_out", False)))
                replay.add_case(con, case)
                print(f"Opt-in replay case {case.case_id} stored locally; private cases remain excluded.")
            elif args.replay_command == "adopt":
                print(f"Active replay rule: {replay.adopt(con, args.run_id, approve=True)}")
            else:
                print(f"Rolled back to: {replay.rollback(con)}")
            return 0
        except (replay.ReplayError, ModelError, OSError, KeyError, TypeError, json.JSONDecodeError, sqlite3.Error) as exc:
            print(f"Replay operation stopped: {exc}", file=sys.stderr)
            return 2
        finally:
            con.close()
    if args.command == "backup":
        target = _database(args.data_dir)
        try:
            if args.backup_command == "create":
                result = backups.create(target, args.destination)
            elif args.backup_command == "verify":
                result = backups.verify(args.path)
            else:
                result = backups.restore(args.path, target, confirm_sha256=args.confirm_sha256)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except (backups.BackupError, OSError, sqlite3.Error) as exc:
            print(f"Backup operation stopped: {exc}", file=sys.stderr)
            return 2
    if args.command in {"edit-start", "edit-resume", "edit-show"}:
        path = _database(args.data_dir)
        state_dir = path.parent
        try:
            if args.command == "edit-start":
                run_id, copied, omitted = edit_agent.create_run(path, args.root, args.project, args.goal, args.model, state_dir, args.simulate)
                print(f"Edit run {run_id} | copied_files={copied} | omitted_files={omitted} | {'SIMULATED' if args.simulate else 'local model upstream locality unverified'}")
                result = edit_agent.run_agent(path, run_id, state_dir)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result.get("state") == "done" else 2
            con = store.connect(path)
            edit_agent.ensure_schema(con)
            try:
                row = con.execute("SELECT * FROM agent_runs WHERE id=?", (args.run_id,)).fetchone()
                if row is None:
                    print(f"Unknown edit run {args.run_id}", file=sys.stderr)
                    return 2
                if args.command == "edit-show":
                    print(json.dumps({k: row[k] for k in row.keys() if k not in {"lease_token"}}, ensure_ascii=False, indent=2))
                    for step in con.execute("SELECT sequence,action_json,observation,progress,time FROM agent_steps WHERE run_id=? ORDER BY sequence", (args.run_id,)):
                        print(json.dumps(dict(step), ensure_ascii=False))
                    return 0
            finally:
                con.close()
            result = edit_agent.run_agent(path, args.run_id, state_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result.get("state") == "done" else 2
        except (edit_agent.AgentError, edit_agent.BusyRun, editing.EditError, OSError, ValueError) as exc:
            print(f"Edit run stopped: {exc}", file=sys.stderr)
            return 2
    if args.command == "memory":
        path = _database(args.data_dir)
        con = store.connect(path)
        try:
            memory.ensure_schema(con)
            with store.transaction(con):
                command = args.memory_command
                if command == "add":
                    source_text = Path(args.source).read_text(encoding="utf-8") if args.source else None
                    result = memory.add(con, args.project, args.content, kind=args.kind, status=args.status, scope=args.scope, sensitivity=args.sensitivity, source_path=str(Path(args.source).resolve()) if args.source else None, source_text=source_text, quote=args.quote)
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif command == "search":
                    print(json.dumps(memory.search(con, args.project, args.query, visibility=args.visibility, limit=args.limit), ensure_ascii=False, indent=2))
                elif command == "inspect":
                    print(json.dumps(memory.inspect(con, args.project, args.node_id, args.visibility), ensure_ascii=False, indent=2))
                elif command == "confirm":
                    memory.confirm(con, args.project, args.node_id)
                    print("Author-confirmed canon recorded.")
                elif command == "correct":
                    print(json.dumps({"correction_id": memory.correct(con, args.project, args.node_id, args.content)}, indent=2))
                elif command == "forget":
                    memory.forget(con, args.project, args.node_id)
                    print("Forgotten. Backups may retain earlier database copies until those backups expire or are removed.")
                elif command == "export":
                    print(json.dumps(memory.export_project(con, args.project), ensure_ascii=False, indent=2))
                elif command == "rebuild":
                    print(json.dumps(memory.rebuild(con, args.project), ensure_ascii=False, indent=2))
                elif command == "link":
                    print(json.dumps({"edge_id": memory.link(con, args.project, args.source_id, args.target_id, args.relation)}, indent=2))
                elif command == "context":
                    print(json.dumps(memory.context_receipt(con, args.project, args.query, visibility=args.visibility, token_budget=args.tokens), ensure_ascii=False, indent=2))
                elif command == "graph":
                    print(json.dumps(memory.graph_expand(con, args.project, args.node_id, visibility=args.visibility), ensure_ascii=False, indent=2))
            return 0
        except (memory.MemoryError, OSError, UnicodeError, sqlite3.Error, ValueError) as exc:
            print(f"Memory operation stopped: {exc}", file=sys.stderr)
            return 2
        finally:
            con.close()
    if args.command == "llama":
        try:
            if args.llama_command == "inspect-runtime":
                print(json.dumps(llama_cpp.inspect_runtime(args.binary, args.required_isa), ensure_ascii=False, indent=2))
            elif args.llama_command == "inspect-gguf":
                available = args.available_mib * 1024**2 if args.available_mib is not None else llama_cpp.available_ram_bytes()
                print(json.dumps(llama_cpp.inspect_gguf(args.model, available_memory_bytes=available), ensure_ascii=False, indent=2))
            elif args.llama_command == "serve":
                process = llama_cpp.launch_cpu_server(args.binary, args.model, required_isa=args.required_isa, threads=args.threads, context=args.context, port=args.port)
                print(f"CPU-only llama.cpp server listening on 127.0.0.1:{args.port}; upstream locality remains unverified. Press Ctrl+C to stop.", flush=True)
                try:
                    return process.wait()
                except KeyboardInterrupt:
                    process.terminate()
                    process.wait(timeout=10)
                    return 130
            return 0
        except (llama_cpp.RuntimeError, OSError, ValueError) as exc:
            print(f"llama.cpp inspection stopped: {exc}", file=sys.stderr)
            return 2
    if args.command == "studio":
        if args.studio_command == "preflight":
            result = studio.privacy_preflight()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["render_enabled"] else 3
    if args.command == "desk":
        try:
            web.serve(args.port, args.data_dir, args.tailscale_host)
            return 0
        except (OSError, ValueError) as exc:
            print(f"Desk did not start: {exc}", file=sys.stderr)
            return 2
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
