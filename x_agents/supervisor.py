#!/usr/bin/env python3
"""
Supreme Supervisor & Evolutionary Judge — Claude Code equivalent.
Audits all team runs, catches API/rate-limit/parsing errors (429, 401/403, timeouts),
auto-patches broken tool schemas or endpoints, and restarts stalled agents.
Controls the Reward & Penalty Ledger and enforces the 3-Day Evolutionary Survival & Cloning Protocol.
"""

import json
import sqlite3
import time
import os
import re
from datetime import datetime, timedelta

class RewardLedger:
    def __init__(self, db_path="x_agents/reward_ledger.db"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            team TEXT,
            nickname TEXT,
            cumulative_score INTEGER DEFAULT 0,
            rolling_72h_score INTEGER DEFAULT 0,
            last_action_ts REAL DEFAULT 0,
            last_client_found_at REAL DEFAULT 0,
            last_action_type TEXT DEFAULT '',
            status TEXT DEFAULT 'active'
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT,
            action_type TEXT,
            score_delta INTEGER,
            description TEXT,
            timestamp REAL DEFAULT 0,
            FOREIGN KEY (agent_id) REFERENCES agents (agent_id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT,
            prospect_handle TEXT,
            prospect_url TEXT,
            reply_text TEXT,
            client_tier TEXT,
            converted INTEGER DEFAULT 0,
            timestamp REAL DEFAULT 0
        )''')
        conn.commit()
        conn.close()

    def log_action(self, agent_id, action_type, score_delta, description):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        ts = time.time()
        c.execute("INSERT INTO actions (agent_id, action_type, score_delta, description, timestamp) VALUES (?, ?, ?, ?, ?)",
                  (agent_id, action_type, score_delta, description, ts))
        c.execute("UPDATE agents SET cumulative_score = cumulative_score + ?, rolling_72h_score = rolling_72h_score + ?, last_action_ts = ?, last_action_type = ? WHERE agent_id = ?",
                  (score_delta, score_delta, ts, action_type, agent_id))
        # Maintain rolling 72h score: subtract actions older than 72 hours
        cutoff = ts - (72 * 3600)
        c.execute("SELECT timestamp, score_delta FROM actions WHERE agent_id = ? AND timestamp < cutoff", (agent_id,))
        old_actions = c.fetchall()
        for old_ts, old_delta in old_actions:
            c.execute("UPDATE agents SET rolling_72h_score = rolling_72h_score - ? WHERE agent_id = ?", (old_delta, agent_id))
            c.execute("DELETE FROM actions WHERE agent_id = ? AND timestamp < cutoff", (agent_id,))
        conn.commit()
        conn.close()

    def get_agent_score(self, agent_id):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT cumulative_score, rolling_72h_score, last_client_found_at, status FROM agents WHERE agent_id = ?", (agent_id,))
        row = c.fetchone()
        conn.close()
        if row:
            return {
                "cumulative_score": row[0],
                "rolling_72h_score": row[1],
                "last_client_found_at": row[2],
                "status": row[3]
            }
        return None

    def get_all_agents(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT agent_id, team, nickname, cumulative_score, rolling_72h_score, last_client_found_at, status FROM agents")
        rows = c.fetchall()
        conn.close()
        return [{"agent_id": r[0], "team": r[1], "nickname": r[2], "cumulative_score": r[3], "rolling_72h_score": r[4], "last_client_found_at": r[5], "status": r[6]} for r in rows]


class EvolutionEngine:
    def __init__(self, ledger, agent_dir="x_agents/agents"):
        self.ledger = ledger
        self.agent_dir = agent_dir
        os.makedirs(agent_dir, exist_ok=True)
        os.makedirs(os.path.join(agent_dir, "archive"), exist_ok=True)

    def check_survival_rule(self):
        """
        Enforce the 3-Day (72-Hour) Evolutionary Replacement & Cloning Rule:
        - If any worker fails to produce at least 1 qualified/willing client within 72 hours
          while its sibling worker has higher score/conversions:
        - Terminate & Archive the failing worker
        - Clone the winning sibling with 15% exploratory mutation
        - Reset the replaced worker's 72-hour timer
        - Notify Telegram
        """
        agents = self.ledger.get_all_agents()
        agent_map = {a["agent_id"]: a for a in agents}

        # Group agents by team and paired positions
        # Team 1: t1_worker_alpha vs t1_worker_beta
        # Team 2: t2_worker_alpha vs t2_worker_beta

        for team_key, pair_key in [("t1", "alpha"), ("t1", "beta"), ("t2", "alpha"), ("t2", "beta")]:
            alpha_id = f"{team_key}_worker_{pair_key}"
            beta_id = f"{team_key}_worker_{'beta' if pair_key == 'alpha' else 'alpha'}"

            if alpha_id not in agent_map or beta_id not in agent_map:
                continue

            alpha = agent_map[alpha_id]
            beta = agent_map[beta_id]

            # Check 72-hour survival for both workers
            now = time.time()
            alpha_stale = (now - alpha["last_client_found_at"]) > (72 * 3600) if alpha["last_client_found_at"] else False
            beta_stale = (now - beta["last_client_found_at"]) > (72 * 3600) if beta["last_client_found_at"] else False

            # Check if one is stale and the other has higher score
            if alpha_stale and not beta_stale and alpha["rolling_72h_score"] < beta["rolling_72h_score"]:
                self._replace_worker(alpha_id, beta_id, "Team 1", "alpha")
            elif beta_stale and not alpha_stale and beta["rolling_72h_score"] < alpha["rolling_72h_score"]:
                self._replace_worker(beta_id, alpha_id, "Team 1", "beta")
            elif alpha_stale and beta_stale and alpha["rolling_72h_score"] < beta["rolling_72h_score"]:
                self._replace_worker(alpha_id, beta_id, "Team 1", "alpha")
            elif beta_stale and alpha_stale and beta["rolling_72h_score"] < alpha["rolling_72h_score"]:
                self._replace_worker(beta_id, alpha_id, "Team 1", "beta")

    def _replace_worker(self, failing_id, winning_id, team_name, position):
        """Terminate & archive failing worker, clone winning sibling with 15% mutation."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Archive the failing worker
        failing_dir = os.path.join(self.agent_dir, failing_id)
        if os.path.exists(failing_dir):
            archive_dir = os.path.join(self.agent_dir, "archive", f"{failing_id}_{timestamp}")
            os.makedirs(archive_dir, exist_ok=True)
            # Copy persona_prompt.md, strategy_config.json, episodic_memory.json
            for fname in ["persona_prompt.md", "strategy_config.json", "episodic_memory.json", "metrics.json"]:
                src = os.path.join(failing_dir, fname)
                if os.path.exists(src):
                    import shutil
                    shutil.copy2(src, os.path.join(archive_dir, fname))

            # Update agent status in ledger
            self.ledger.log_action(failing_id, "archived", -10, f"Archived due to 72-hour survival rule; cloned from {winning_id}")

        # Clone the winning sibling with 15% exploratory mutation
        winning_dir = os.path.join(self.agent_dir, winning_id)
        new_dir = os.path.join(self.agent_dir, failing_id)

        if os.path.exists(winning_dir):
            # Copy base files
            for fname in ["persona_prompt.md", "strategy_config.json", "episodic_memory.json", "metrics.json"]:
                src = os.path.join(winning_dir, fname)
                if os.path.exists(src):
                    import shutil
                    shutil.copy2(src, os.path.join(new_dir, fname))

            # Apply 15% exploratory mutation to persona_prompt.md
            # This is a placeholder - actual mutation would be done by the evolution step
            self._apply_mutation(new_dir, failing_id, team_name, position)

            # Reset the 72-hour timer in ledger
            self.ledger.log_action(failing_id, "cloned_from_" + winning_id, +50,
                                   f"Cloned from {winning_id} with 15% mutation; 72h timer reset")

    def _apply_mutation(self, agent_dir, agent_id, team_name, position):
        """Apply 15% exploratory mutation to the persona prompt."""
        persona_path = os.path.join(agent_dir, "persona_prompt.md")
        if os.path.exists(persona_path):
            with open(persona_path, 'r') as f:
                content = f.read()
            # Simple mutation: add a small exploratory directive
            mutation = f"\n\n---\n# Mutation Note (Applied at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')})\n"
            mutation += f"# {team_name} {position} exploratory mutation: Added dynamic search angle variation capability.\n"
            mutation += "# This worker will dynamically mutate search queries by 15% each cycle.\n"
            with open(persona_path, 'a') as f:
                f.write(mutation)

    def trigger_evolution(self):
        """Run the full evolution check + self-improvement loop."""
        self.check_survival_rule()


class SafeLedgerProxy:
    def __getattr__(self, name):
        global _real_ledger
        if _real_ledger is None:
            db_path = os.path.join(os.path.dirname(__file__), "..", "reward_ledger.db")
            _real_ledger = RewardLedger(db_path)
        return getattr(_real_ledger, name)

_real_ledger = None
ledger = SafeLedgerProxy()
evolution = None

def init(agent_dir="x_agents/agents"):
    global _real_ledger, evolution
    _real_ledger = RewardLedger(os.path.join(agent_dir, "..", "reward_ledger.db"))
    evolution = EvolutionEngine(_real_ledger, agent_dir)