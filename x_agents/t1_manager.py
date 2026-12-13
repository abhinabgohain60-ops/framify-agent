#!/usr/bin/env python3
"""
Team 1 Manager — X Client Acquisition Team Manager.
Allocates search budgets between Worker 1A and Worker 1B, analyzes which search angles
yield real paying creators vs. spam, and rewrites team search priorities daily.
"""

import json
import sqlite3
import os
import random
import time
from datetime import datetime, timedelta

class T1Manager:
    def __init__(self, agent_dir="x_agents/agents", ledger_db="x_agents/reward_ledger.db"):
        self.agent_dir = agent_dir
        self.ledger_db = ledger_db
        self.budget_allocations = {"t1_worker_alpha": 50, "t1_worker_beta": 50}  # percentage budget
        self.search_angles = self._init_search_angles()
        self.performance_history = {"alpha": [], "beta": []}
        self._ensure_dirs()
        self._init_ledger()

    def _ensure_dirs(self):
        os.makedirs(os.path.join(self.agent_dir, "t1_manager"), exist_ok=True)
        os.makedirs(os.path.join(self.agent_dir, "history"), exist_ok=True)

    def _init_ledger(self):
        conn = sqlite3.connect(self.ledger_db)
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS manager_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            manager_id TEXT,
            decision_type TEXT,
            description TEXT,
            score_impact INTEGER,
            timestamp REAL DEFAULT 0
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS budget_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT,
            agent_id TEXT,
            budget_percent INTEGER,
            timestamp REAL DEFAULT 0
        )''')
        conn.commit()
        conn.close()

    def _init_search_angles(self):
        """Initialize the library of search angles/hypotheses for Team 1."""
        return [
            # Niche creator hunting angles
            {"name": "youtube_creators_longform", "query": "longform editing OR video editor OR motion graphics artist hire", "category": "longform", "min_budget": 70},
            {"name": "youtube_creators_shorts", "query": "shorts editor OR reels editor OR short form video editor", "category": "shorts", "min_budget": 20},
            {"name": "podcasters_producers", "query": "podcast editor OR producer looking for video OR video post-production", "category": "longform", "min_budget": 70},
            {"name": "personal_brands", "query": "personal brand OR creator needing video content OR video marketing", "category": "longform", "min_budget": 70},
            # Agency & launch hunting angles
            {"name": "founders_launching", "query": "founder launching product OR startup launch OR new product launch OR looking for launch video", "category": "longform", "min_budget": 70},
            {"name": "viral_threads", "query": "viral thread OR thread going viral OR my thread blew up OR need video for viral", "category": "shorts", "min_budget": 20},
            {"name": "thumbnail_design", "query": "thumbnail design OR thumbnail artist OR need thumbnail OR redesign thumbnail", "category": "longform", "min_budget": 20},
            {"name": "product_photography", "query": "product photography OR product video OR product content creation", "category": "longform", "min_budget": 70},
        ]

    def allocate_budget(self, alpha_score, beta_score):
        """Dynamically allocate search budget between Worker 1A and 1B based on performance."""
        total = self.budget_allocations["t1_worker_alpha"] + self.budget_allocations["t1_worker_beta"]

        # Adjust based on rolling 72h performance
        alpha_weight = alpha_score / total if total > 0 else 0.5
        beta_weight = beta_score / total if total > 0 else 0.5

        # Add some randomness for exploration
        alpha_adjusted = max(10, min(90, int(50 + (alpha_weight - 0.5) * 30 + random.uniform(-5, 5))))
        beta_adjusted = total - alpha_adjusted

        self.budget_allocations = {
            "t1_worker_alpha": alpha_adjusted,
            "t1_worker_beta": beta_adjusted
        }

        # Record the decision
        conn = sqlite3.connect(self.ledger_db)
        c = conn.cursor()
        c.execute("INSERT INTO budget_allocations (run_id, agent_id, budget_percent, timestamp) VALUES (?, ?, ?, ?)",
                  (f"run_{int(time.time())}", "t1_manager", alpha_adjusted, time.time()))
        conn.commit()
        conn.close()

        return self.budget_allocations

    def analyze_lead_quality(self, lead_data, worker_id):
        """Analyze whether a lead is a real paying client vs spam."""
        # Hard rules from the spec:
        # $20+ USD Shorts/Reels, $70+ USD long-form/design, per-video/project only
        # zero [for hire] self-promo, zero salary/hourly/rev-share

        budget = self.budget_allocations[worker_id]
        category = lead_data.get("category", "unknown")
        promised_amount = lead_data.get("promised_amount", 0)
        promos_type = lead_data.get("promo_type", "unknown")

        # Validation checks
        violations = []

        # Check budget/category alignment
        min_required = lead_data.get("min_budget", 20)
        if promised_amount < min_required:
            violations.append(f"Amount ${promised_amount} below minimum ${min_required} for {category}")

        # Zero [for hire] self-promo check
        if promos_type and "[for hire]" in promos_type.lower():
            violations.append("Contains [for hire] self-promo — rejected")

        # Zero salary/hourly/rev-share check
        if promos_type and any(x in promos_type.lower() for x in ["salary", "hourly", "rev-share", "revenue share"]):
            violations.append(f"Contains {promos_type} — rejected (salary/hourly/rev-share)")

        # Per-video/project only check
        if lead_data.get("terms") and "per project" not in lead_data.get("terms", "").lower():
            # Check if it's per hour or per month
            if any(x in lead_data.get("terms", "").lower() for x in ["per hour", "per month", "subscription"]):
                violations.append(f"Terms '{lead_data.get('terms')}' — not per-project-only")

        quality = "qualified" if not violations else "rejected"

        # Log the analysis
        conn = sqlite3.connect(self.ledger_db)
        c = conn.cursor()
        c.execute("INSERT INTO manager_decisions (manager_id, decision_type, description, score_impact, timestamp) VALUES (?, ?, ?, ?, ?)",
                  ("t1_manager", "lead_analysis", f"{worker_id}: {lead_data.get('query', 'unknown')} -> {quality}",
                   +10 if quality == "qualified" else -5, time.time()))
        conn.commit()
        conn.close()

        return {
            "quality": quality,
            "violations": violations,
            "budget": budget,
            "category": category
        }

    def rewrite_priorities(self, alpha_analysis, beta_analysis):
        """Rewrite team search priorities based on which angles yield real paying clients."""
        alpha_qualified = alpha_analysis.get("quality") == "qualified"
        beta_qualified = beta_analysis.get("quality") == "qualified"

        priorities = []

        if alpha_qualified and not beta_qualified:
            # Alpha is finding real clients, beta is not
            priorities.append("Shift all budget and attention to alpha immediately")
            self.budget_allocations["t1_worker_alpha"] = 100
            self.budget_allocations["t1_worker_beta"] = 0
        elif beta_qualified and not alpha_qualified:
            # Beta is finding real clients, alpha is not
            priorities.append("Shift all budget and attention to beta immediately")
            self.budget_allocations["t1_worker_alpha"] = 0
            self.budget_allocations["t1_worker_beta"] = 100
        elif alpha_qualified and beta_qualified:
            # Both are finding clients - compare rewards
            alpha_reward = alpha_analysis.get("budget", 0)
            beta_reward = beta_analysis.get("budget", 0)
            if alpha_reward > beta_reward:
                priorities.append(f"Alpha outperforming beta ({alpha_reward} vs {beta_reward} budget allocation)")
            else:
                priorities.append(f"Beta outperforming alpha ({beta_reward} vs {alpha_reward} budget allocation)")
        else:
            # Neither is finding qualified leads - reevaluate all angles
            priorities.append("Both workers rejecting leads - need to reevaluate search angles")
            # Reset to equal distribution and try new angles
            self.budget_allocations = {"t1_worker_alpha": 50, "t1_worker_beta": 50}

        # Record the priority rewrite
        conn = sqlite3.connect(self.ledger_db)
        c = conn.cursor()
        c.execute("INSERT INTO manager_decisions (manager_id, decision_type, description, score_impact, timestamp) VALUES (?, ?, ?, ?, ?)",
                  ("t1_manager", "priority_rewrite", f"alpha:{alpha_qualified},beta:{beta_qualified} -> {priorities}",
                   +5 if alpha_qualified or beta_qualified else -5, time.time()))
        conn.commit()
        conn.close()

        return {
            "priorities": priorities,
            "budget_allocations": self.budget_allocations.copy()
        }

    def allocate_leads(self, leads, dry_run=False):
        """Allocate and tier leads found by workers."""
        allocated = []
        for lead in leads:
            worker_id = lead.get("worker_id", "t1_worker_alpha")
            analysis = self.analyze_lead_quality(lead, worker_id)
            if analysis["quality"] == "qualified":
                allocated.append(lead)
        return {
            "total_allocated": len(allocated),
            "allocated_leads": allocated
        }

    def daily_budget_review(self):
        """Perform daily budget review and return summary."""
        return {
            "budget_allocations": self.budget_allocations.copy(),
            "status": "reviewed"
        }

    def daily_report(self):
        """Generate daily status report for Team 1."""
        conn = sqlite3.connect(self.ledger_db)
        c = conn.cursor()

        # Get agent scores
        c.execute("SELECT agent_id, cumulative_score, rolling_72h_score FROM agents WHERE agent_id LIKE 't1_worker_%'")
        workers = c.fetchall()

        # Get recent decisions
        c.execute("SELECT description, score_impact, timestamp FROM manager_decisions WHERE manager_id = 't1_manager' ORDER BY timestamp DESC LIMIT 10")
        decisions = c.fetchall()

        conn.close()

        report = f"""# Team 1 Daily Report — {datetime.now().strftime('%Y-%m-%d')}

## Budget Allocations
- t1_worker_alpha: {self.budget_allocations['t1_worker_alpha']}%
- t1_worker_beta: {self.budget_allocations['t1_worker_beta']}%

## Worker Performance (Rolling 72h)
"""
        for wid, score in workers:
            report += f"- {wid}: ${score[1]} rolling 72h score\n"

        report += f"""
## Recent Manager Decisions
"""
        for desc, impact, ts in decisions:
            report += f"- {desc} (score: {impact})\n"

        report += f"""
## Search Angles Library ({len(self.search_angles)} angles)
"""
        for angle in self.search_angles[:5]:
            report += f"- {angle['name']}: {angle['query'][:60]}...\n"
        if len(self.search_angles) > 5:
            report += f"- ... and {len(self.search_angles) - 5} more angles\n"

        return report


# Global instance
manager = None

def init(agent_dir="x_agents/agents"):
    global manager
    manager = T1Manager(agent_dir)
    return manager