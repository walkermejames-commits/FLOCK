"""Deterministic, model-free Finish cards from saved Flock state."""
from __future__ import annotations
import json
import sqlite3
import time
from pathlib import Path
from . import db


def preferences(database: Path | str) -> dict[str, str | None]:
    con = db.connect(database)
    try:
        row = con.execute("SELECT pinned_project,dismissed_project FROM finish_preferences WHERE singleton=1").fetchone()
        return {"pinned_project": row[0] if row else None, "dismissed_project": row[1] if row else None}
    finally:
        con.close()


def set_preference(database: Path | str, action: str, project: str) -> dict[str, str | None]:
    if not isinstance(action, str) or action not in {"pin", "unpin", "dismiss"}:
        raise ValueError("Finish action must be pin, unpin or dismiss")
    if not isinstance(project, str) or not project.strip() or len(project) > 120:
        raise ValueError("Choose a valid project")
    card = finish_card(database, project, honor_preferences=False)
    if not card["available"] or card["project"] != project:
        raise ValueError("No ordinary-scope Finish card is available for this project")
    con = db.connect(database)
    try:
        with db.transaction(con):
            row = con.execute("SELECT pinned_project,dismissed_project FROM finish_preferences WHERE singleton=1").fetchone()
            pinned = row[0] if row else None
            dismissed = row[1] if row else None
            if action == "pin":
                pinned, dismissed = project, None
            elif action == "unpin" and pinned == project:
                pinned = None
            elif action == "dismiss":
                dismissed = project
                if pinned == project:
                    pinned = None
            con.execute("INSERT INTO finish_preferences(singleton,pinned_project,dismissed_project,updated_at) VALUES(1,?,?,?) ON CONFLICT(singleton) DO UPDATE SET pinned_project=excluded.pinned_project,dismissed_project=excluded.dismissed_project,updated_at=excluded.updated_at", (pinned, dismissed, time.time()))
    finally:
        con.close()
    return preferences(database)


def finish_card(database: Path | str, project: str | None = None, *, honor_preferences: bool = True) -> dict[str, object]:
    con = db.connect(database)
    try:
        pref = con.execute("SELECT pinned_project,dismissed_project FROM finish_preferences WHERE singleton=1").fetchone() if honor_preferences else None
        pinned_project = pref[0] if pref else None
        dismissed_project = pref[1] if pref else None
        if pinned_project:
            project = pinned_project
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
        fallback_next = "In five minutes, review the last saved result and write one specific next action."
        if job is None and agent is None:
            return {"project": project, "available": False, "reason": "No saved ordinary-scope task evidence yet", "inference_used": False, "pinned": False, "dismissed": dismissed_project == project}
        if agent and agent["state"] in {"paused", "failed"}:
            card = {"project": agent["project"], "available": True, "kind": "code", "goal": agent["goal"],
                    "last_proven_change": "No verified patch recorded.",
                    "pending_patch": agent["best_diff"] or "No patch staged.",
                    "failing_check": agent["stop_reason"] or agent["last_observation"] or "No unresolved check recorded.",
                    "obstacle": agent["stop_reason"] or agent["last_observation"] or "No unresolved obstacle recorded.",
                    "next_action": agent["next_action"] or "In five minutes, inspect the saved diff and its recorded verification evidence.", "inference_used": False}
        else:
            card = {"project": job["project"] if job else project, "available": True, "kind": "job",
                    "goal": job["goal"] if job else agent["goal"],
                    "last_proven_change": job["result"] if job and job["state"] == "done" else "No completed result is recorded.",
                    "obstacle": job["reason"] if job and job["reason"] else "No unresolved obstacle recorded.",
                    "next_action": job["next_action"] if job and job["next_action"] else fallback_next, "inference_used": False}
        card["last_approved_scene_decision"] = decision[0] if decision else None
        card["open_continuity_question"] = conflict[0] if conflict else None
        card["pinned"] = pinned_project == card["project"]
        card["dismissed"] = dismissed_project == card["project"]
        return card
    finally:
        con.close()
