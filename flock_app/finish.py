"""Deterministic, model-free Finish cards from saved Flock state."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from . import db


def finish_card(database: Path | str, project: str | None = None) -> dict[str, object]:
    con = db.connect(database)
    try:
        if project is None:
            row = con.execute("SELECT project FROM jobs ORDER BY created_at DESC,id DESC LIMIT 1").fetchone()
            if row is not None:
                project = row[0]
        jobs = con.execute("SELECT id,project,goal,state,reason,next_action,result,created_at,policy_snapshot FROM jobs WHERE project=? ORDER BY created_at DESC,id DESC", (project,)).fetchall() if project else []
        job = None
        for candidate in jobs:
            try:
                policy = json.loads(candidate["policy_snapshot"])
            except (TypeError, json.JSONDecodeError):
                continue
            if policy.get("sensitivity", "ordinary") == "ordinary":
                job = candidate
                break
        agent = None
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_runs'").fetchone():
            agent = con.execute("SELECT project,goal,state,best_diff,last_observation,stop_reason,next_action,created_at FROM agent_runs WHERE project=? ORDER BY created_at DESC LIMIT 1", (project,)).fetchone() if project else None
        decision = conflict = None
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_nodes'").fetchone() and project:
            decision = con.execute("SELECT content FROM memory_nodes WHERE project=? AND kind='decision' AND status='author_confirmed' AND sensitivity='ordinary' ORDER BY updated_at DESC LIMIT 1", (project,)).fetchone()
            conflict = con.execute("SELECT content FROM memory_nodes WHERE project=? AND status='conflict' AND sensitivity='ordinary' ORDER BY updated_at DESC LIMIT 1", (project,)).fetchone()
        if job is None and agent is None:
            return {"project": project, "available": False, "reason": "No saved ordinary-scope task evidence yet", "inference_used": False}
        if agent and agent["state"] in {"paused", "failed"}:
            card = {"project": agent["project"], "available": True, "kind": "code", "goal": agent["goal"],
                    "last_proven_change": "No verified patch recorded.",
                    "pending_patch": agent["best_diff"] or "No patch staged.",
                    "failing_check": agent["stop_reason"] or agent["last_observation"] or "No unresolved check recorded.",
                    "obstacle": agent["stop_reason"] or agent["last_observation"] or "No unresolved obstacle recorded.",
                    "next_action": agent["next_action"] or "Inspect the saved diff and evidence.", "inference_used": False}
        else:
            card = {"project": job["project"] if job else project, "available": True, "kind": "job",
                    "goal": job["goal"] if job else agent["goal"],
                    "last_proven_change": job["result"] if job and job["state"] == "done" else "No completed result is recorded.",
                    "obstacle": job["reason"] if job and job["reason"] else "No unresolved obstacle recorded.",
                    "next_action": job["next_action"] if job and job["next_action"] else "Resume the saved task when ready.", "inference_used": False}
        card["last_approved_scene_decision"] = decision[0] if decision else None
        card["open_continuity_question"] = conflict[0] if conflict else None
        return card
    finally:
        con.close()
