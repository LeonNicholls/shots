"""Isolated Git repository + SQLite durable checkpoint state machine."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


class StoreError(RuntimeError):
    """Raised when Git or SQLite project store operations fail."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL,
    status TEXT NOT NULL,
    current_phase TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    phase TEXT NOT NULL,
    status TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS human_gates (
    gate_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    prompt TEXT NOT NULL,
    status TEXT NOT NULL,
    notes TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    FOREIGN KEY (run_id) REFERENCES runs(run_id)
);
"""


class ProjectStore:
    """Manages an isolated screenplay project's Git history and SQLite checkpoints."""

    def __init__(self, project_dir: str | Path) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.db_path = self.project_dir / "runtime" / "state.db"

    # ------------------------------------------------------------------
    # Git helpers (always scoped strictly to self.project_dir)
    # ------------------------------------------------------------------
    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(self.project_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        if check and proc.returncode != 0:
            raise StoreError(
                f"git {' '.join(args)} failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return proc

    def head_commit(self) -> str:
        return self._git("rev-parse", "HEAD").stdout.strip()

    def current_branch(self) -> str:
        branch = self._git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        return branch

    # ------------------------------------------------------------------
    # SQLite helpers
    # ------------------------------------------------------------------
    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    # ------------------------------------------------------------------
    # Project lifecycle
    # ------------------------------------------------------------------
    @classmethod
    def init_project(
        cls,
        project_dir: str | Path,
        slug: str,
        genre: str,
        budget_tier: str,
        title: str | None = None,
        *,
        format_type: str = "feature",
        episode_count: int | None = None,
        chapters_per_episode: int | None = None,
        max_unique_locations: int | None = None,
        max_on_camera_characters: int | None = None,
        max_voice_only_characters: int | None = None,
        prefer_catalog_sets: bool | None = None,
        concept_brief: dict[str, Any] | None = None,
    ) -> "ProjectStore":
        """Create a new isolated screenplay Git repo + SQLite state machine."""
        from ..state.schemas import BudgetCharter

        root = Path(project_dir).resolve()
        for rel in (
            "plan",
            "state/personas",
            "script/scenes",
            "exports",
            "runtime",
        ):
            (root / rel).mkdir(parents=True, exist_ok=True)

        gitignore = root / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text(
                "runtime/state.db\n"
                "runtime/state.db-journal\n"
                "runtime/state.db-wal\n"
                "runtime/state.db-shm\n"
                "__pycache__/\n"
                "*.pyc\n",
                encoding="utf-8",
            )

        charter = BudgetCharter.for_preset(
            genre=genre,
            tier=budget_tier,
            format_type=format_type,
            episode_count=episode_count,
            chapters_per_episode=chapters_per_episode,
            max_unique_locations=max_unique_locations,
            max_on_camera_characters=max_on_camera_characters,
            max_voice_only_characters=max_voice_only_characters,
            prefer_catalog_sets=prefer_catalog_sets,
            concept_brief=concept_brief,
        )
        (root / "plan" / "01_charter.json").write_text(
            json.dumps(
                {
                    "slug": slug,
                    "title": title or slug.replace("_", " ").title(),
                    **charter.to_dict(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        empty_files = {
            "state/entities.json": {
                "characters": {},
                "locations": {},
                "props": {},
                "facts": {},
                "audit_log": [],
            },
            "state/obligations.json": {"obligations": {}},
            "state/plot_dag.json": {"nodes": {}, "edges": []},
            "state/story_kg.json": {"edges": []},
        }
        for rel, payload in empty_files.items():
            target = root / rel
            if not target.exists():
                target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

        display_title = title or slug.replace("_", " ").upper()
        title_page = root / "script" / "title_page.fountain"
        if not title_page.exists():
            title_page.write_text(
                f"Title: {display_title}\n"
                f"Credit: Written by\n"
                f"Author: Feature Writer\n"
                f"Draft date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}\n",
                encoding="utf-8",
            )

        full_script = root / "script" / "full_script.fountain"
        if not full_script.exists():
            full_script.write_text(title_page.read_text(encoding="utf-8") + "\n", encoding="utf-8")

        store = cls(root)
        store._init_db()

        if not (root / ".git").exists():
            store._git("init")
        store._git("config", "user.name", "Feature Writer")
        store._git("config", "user.email", "feature-writer@local")

        run_id = f"{slug}-run-001"
        now = _utc_now()
        with store._connect() as conn:
            existing = conn.execute("SELECT run_id FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO runs (run_id, slug, status, current_phase, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, slug, "active", "phase_0_init", now, now),
                )

        store.commit_step(
            run_id=run_id,
            step_id="init",
            phase="phase_0_init",
            message=f"Initialize {format_type} project '{slug}' ({genre}, {budget_tier})",
            payload={"slug": slug, "genre": genre, "budget_tier": budget_tier, "format_type": format_type},
        )
        return store

    def default_run_id(self) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT run_id FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()
            if not row:
                raise StoreError("No runs found in runtime/state.db")
            return str(row["run_id"])

    def completed_steps(self, run_id: str | None = None) -> set[str]:
        """Return step_ids that have a completed checkpoint for run_id."""
        target_run = run_id or self.default_run_id()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT step_id FROM checkpoints WHERE run_id = ? AND status = 'completed'",
                (target_run,),
            ).fetchall()
        return {str(r["step_id"]) for r in rows}

    def completed_polished_episodes(self, run_id: str | None = None) -> set[int]:
        """Return episode numbers already polished via pilot or whole-episode showrunner checkpoints."""
        target_run = run_id or self.default_run_id()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT step_id, phase, payload_json FROM checkpoints "
                "WHERE run_id = ? AND status = 'completed' "
                "AND (phase = 'showrunner_episode_polish' OR step_id = 'pilot_showrunner_polish')",
                (target_run,),
            ).fetchall()
        done_eps: set[int] = set()
        for r in rows:
            if str(r["step_id"]) == "pilot_showrunner_polish":
                done_eps.add(1)
            try:
                payload = json.loads(str(r["payload_json"] or "{}"))
                for ep in payload.get("episodes") or []:
                    done_eps.add(int(ep))
            except Exception:
                continue
        return done_eps

    def gate_status(self, gate_id: str) -> str | None:
        """Return current status ('pending', 'approved', or None) for gate_id."""
        with self._connect() as conn:
            row = conn.execute("SELECT status FROM human_gates WHERE gate_id = ?", (gate_id,)).fetchone()
        return str(row["status"]) if row else None

    def commit_step(
        self,
        run_id: str,
        step_id: str,
        phase: str,
        message: str,
        payload: dict[str, Any] | None = None,
        status: str = "completed",
    ) -> str:
        """Stage project files, create an atomic Git commit, and log a SQLite checkpoint."""
        self._git("add", "-A")
        dirty = bool(self._git("status", "--porcelain").stdout.strip())
        full_msg = f"[{phase}:{step_id}] {message}"
        if dirty:
            self._git("commit", "-m", full_msg)
        else:
            self._git("commit", "--allow-empty", "-m", full_msg)
        commit_sha = self.head_commit()
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO checkpoints (run_id, step_id, phase, status, git_commit, payload_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, step_id, phase, status, commit_sha, json.dumps(payload or {}), now),
            )
            conn.execute(
                "UPDATE runs SET current_phase = ?, updated_at = ? WHERE run_id = ?",
                (phase, now, run_id),
            )
        return commit_sha

    def pause_for_human(
        self,
        run_id: str,
        gate_id: str,
        artifact_path: str,
        prompt: str,
    ) -> None:
        """Pause run execution in SQLite for asynchronous human review."""
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO human_gates "
                "(gate_id, run_id, artifact_path, prompt, status, notes, created_at, resolved_at) "
                "VALUES (?, ?, ?, ?, 'pending', '', ?, NULL)",
                (gate_id, run_id, artifact_path, prompt, now),
            )
            conn.execute(
                "UPDATE runs SET status = 'paused_for_human', updated_at = ? WHERE run_id = ?",
                (now, run_id),
            )

    def approve_gate(self, gate_id: str, notes: str = "") -> dict[str, Any]:
        """Approve a pending human gate and resume the associated run."""
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM human_gates WHERE gate_id = ?", (gate_id,)).fetchone()
            if not row:
                raise StoreError(f"Unknown gate_id: {gate_id}")
            conn.execute(
                "UPDATE human_gates SET status = 'approved', notes = ?, resolved_at = ? WHERE gate_id = ?",
                (notes, now, gate_id),
            )
            conn.execute(
                "UPDATE runs SET status = 'active', updated_at = ? WHERE run_id = ?",
                (now, row["run_id"]),
            )
        return {"gate_id": gate_id, "run_id": row["run_id"], "status": "approved", "resolved_at": now}

    def create_branch(self, branch_name: str, from_ref: str = "HEAD") -> str:
        """Create and switch to a structural branch inside the isolated project repo."""
        self._git("checkout", "-b", branch_name, from_ref)
        return self.head_commit()

    def checkout_branch(self, branch_name: str) -> str:
        """Switch branches inside the isolated project repo."""
        self._git("checkout", branch_name)
        return self.head_commit()

    def rollback_to_commit(
        self,
        commit_sha: str,
        run_id: str | None = None,
        backup_branch: str | None = None,
    ) -> dict[str, Any]:
        """Deterministically roll back project files to a previous Git commit."""
        target_run = run_id or self.default_run_id()
        prev_head = self.head_commit()
        if backup_branch:
            self._git("branch", "-f", backup_branch, prev_head)
        self._git("reset", "--hard", commit_sha)
        new_head = self.head_commit()
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO checkpoints (run_id, step_id, phase, status, git_commit, payload_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    target_run,
                    "rollback",
                    "rollback",
                    "rolled_back",
                    new_head,
                    json.dumps({"from_commit": prev_head, "to_commit": new_head, "backup_branch": backup_branch}),
                    now,
                ),
            )
            conn.execute("UPDATE runs SET updated_at = ? WHERE run_id = ?", (now, target_run))
        return {"previous_head": prev_head, "current_head": new_head, "backup_branch": backup_branch}

    def get_status(self) -> dict[str, Any]:
        """Return current Git branch/HEAD and latest SQLite run/checkpoint/gates."""
        with self._connect() as conn:
            run_row = conn.execute("SELECT * FROM runs ORDER BY updated_at DESC LIMIT 1").fetchone()
            ckpt_row = conn.execute("SELECT * FROM checkpoints ORDER BY id DESC LIMIT 1").fetchone()
            gates = conn.execute(
                "SELECT gate_id, artifact_path, prompt, status, created_at FROM human_gates WHERE status = 'pending'"
            ).fetchall()
        return {
            "project_dir": str(self.project_dir),
            "branch": self.current_branch(),
            "head_commit": self.head_commit(),
            "run": dict(run_row) if run_row else None,
            "latest_checkpoint": dict(ckpt_row) if ckpt_row else None,
            "pending_gates": [dict(g) for g in gates],
        }
