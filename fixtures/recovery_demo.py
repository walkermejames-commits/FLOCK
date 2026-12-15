"""Two-process, SIMULATED demo of a durable job surviving a model outage."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flock_app import db
from flock_app.jobs import run_job
from flock_app.runner import ModelError


def _phase(name: str, database: Path) -> None:
    if name == "start":
        con = db.connect(database)
        job = db.create_job(con, "recovery-demo", "Continue after a temporary outage", "fixture", simulated=True)
        con.close()
        with patch("flock_app.jobs.simulated_answer", side_effect=ModelError("SIMULATED: local route unavailable")):
            try:
                run_job(database, job)
            except ModelError:
                pass
            else:
                raise RuntimeError("SIMULATED outage was not observed")
        con = db.connect(database)
        row = con.execute("SELECT state,goal FROM jobs WHERE id=?", (job,)).fetchone()
        con.close()
        if tuple(row) != ("waiting_for_model", "Continue after a temporary outage"):
            raise RuntimeError(f"Unexpected saved checkpoint: {tuple(row)}")
        print(f"SIMULATED process 1: job {job} saved as waiting_for_model; original goal preserved")
        return

    if name == "resume":
        with patch("flock_app.jobs.simulated_answer", return_value="Recovered after the simulated outage"):
            answer = run_job(database, 1)
        con = db.connect(database)
        row = con.execute("SELECT state,result FROM jobs WHERE id=1").fetchone()
        con.close()
        if answer != "Recovered after the simulated outage" or tuple(row) != ("done", answer):
            raise RuntimeError(f"Unexpected resumed job: {tuple(row)}")
        print("SIMULATED process 2: resumed job 1 and saved a verified result")
        return

    raise ValueError("Unknown demo phase")


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] in {"start", "resume"}:
        _phase(sys.argv[1], Path(sys.argv[2]))
        return 0

    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="flock-recovery-demo-") as temp:
        database = Path(temp) / "flock.sqlite3"
        for phase in ("start", "resume"):
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), phase, str(database)],
                cwd=repo,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or f"Demo phase {phase} exited {result.returncode}")
            print(result.stdout.strip())
    print("SIMULATED demo complete; temporary database removed; no model or provider was called")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
