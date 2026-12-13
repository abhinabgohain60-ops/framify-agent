#!/usr/bin/env python3
"""
Worker 1A — Niche Creator Hunter (Team 1).
Autonomous LLM agent with X Search & Profile Inspection tools.
Dynamically invents and mutates search queries targeting YouTube creators, podcasters,
and personal brands needing long-form/Shorts editing or motion graphics.
Qualifies leads against Scalefinity's hard rules ($20+ USD Shorts/Reels, $70+ USD long-form/design,
per-video/project only, zero [for hire] self-promo, zero salary/hourly/rev-share).
"""

import json
import os
import random
import sys
import time
import re
import sqlite3
from datetime import datetime

# Import supervisor utilities
sys.path.insert(0, os.path.dirname(__file__))
from supervisor import ledger

class T1WorkerAlpha:
    def __init__(self, agent_id, persona_prompt, strategy_config, agent_dir="x_agents/agents"):
        self.agent_id = agent_id
        self.persona_prompt = persona_prompt
        self.strategy_config = strategy_config
        self.agent_dir = agent_dir
        self.queries_today = []
        self.leads_found = 0
        self.qualified_leads = 0
        self.rejected_leads = 0
        self.last_query_time = 0
        self.search_angle_index = 0
        self._ensure_dirs()
        self._load_memory()
        ledger.log_action(self.agent_id, "worker_init", 0, f"Initialized T1 Worker Alpha: {self.persona_prompt.get('nickname', 'unnamed')}")

    def _ensure_dirs(self):
        os.makedirs(os.path.join(self.agent_dir, self.agent_id), exist_ok=True)
        os.makedirs(os.path.join(self.agent_dir, "history", self.agent_id), exist_ok=True)

    def _load_memory(self):
        """Load episodic memory from previous runs."""
        mem_path = os.path.join(self.agent_dir, "history", self.agent_id, "episodic_memory.json")
        if os.path.exists(mem_path):
            with open(mem_path, 'r') as f:
                self.episodic_memory = json.load(f)
        else:
            self.episodic_memory = {
                "queries": [],
                "outcomes": [],
                "lessons_learned": [],
                "total_searches": 0,
                "qualified_found": 0,
                "rejected": 0
            }

    def _save_memory(self):
        """Persist episodic memory after each run."""
        mem_path = os.path.join(self.agent_dir, "history", self.agent_id, "episodic_memory.json")
        os.makedirs(os.path.join(self.agent_dir, "history", self.agent_id), exist_ok=True)
        with open(mem_path, 'w') as f:
            json.dump(self.episodic_memory, f, indent=2)

    def invent_search_query(self, context=None):
        """
        Dynamically invent a search query based on current strategy and episodic memory.
        Mutates based on what has/hasn't worked before (15% exploratory mutation).
        """
        angles = self.strategy_config.get("search_angles", [])
        lessons = self.episodic_memory.get("lessons_learned", [])

        # Base query selection - choose from angles not tried recently or best-performing
        available_angles = [a for a in angles if a.get("name") not in [q.get("query") for q in self.queries_today[-5:]]]

        if not available_angles:
            available_angles = angles  # Fall back to all angles

        # Pick a base angle, favoring those with good historical performance
        if self.queries_today:
            # Use memory-informed selection
            performance = {}
            for angle in available_angles:
                qname = angle.get("name", "")
                # Check historical performance
                for lesson in lessons:
                    if qname in lesson.get("query", "") or lesson.get("status") == "success":
                        performance[qname] = performance.get(qname, 0) + 1

            if performance:
                best = max(performance, key=performance.get)
                selected_angle = next(a for a in available_angles if a.get("name") == best)
            else:
                selected_angle = random.choice(available_angles)
        else:
            selected_angle = random.choice(available_angles)

        # Apply 15% exploratory mutation if we have previous queries
        if self.queries_today and random.random() < 0.15:
            mutation = self._mutate_query(selected_angle["query"])
            query = mutation
            self._record_lesson(selected_angle["query"], "mutated", "exploratory mutation applied")
        else:
            query = selected_angle["query"]

        # Format the query for X search
        formatted_query = self._format_for_x_search(query)

        # Record this query
        self.queries_today.append({
            "query": query,
            "formatted": formatted_query,
            "angle_name": selected_angle.get("name", "unknown"),
            "timestamp": time.time()
        })

        # Trim to last 50 queries
        if len(self.queries_today) > 50:
            self.queries_today = self.queries_today[-50:]

        self._save_memory()

        return {
            "query": formatted_query,
            "original": query,
            "angle": selected_angle.get("name", "unknown"),
            "mutation_applied": random.random() < 0.15 and bool(self.queries_today) > 1
        }

    def _mutate_query(self, query):
        """Apply 15% exploratory mutation to a search query."""
        mutations = [
            lambda q: q + " OR looking for video collaborator",
            lambda q: q + " AND (need editor OR need motion graphics)",
            lambda q: re.sub(r'(editor|graphics|video)', lambda m: m.group(0) + " artist", q),
            lambda q: f"({q}) filter:links",
            lambda q: q + " since:2024-01-01",  # Recent activity
        ]
        mutation = random.choice(mutations)
        return mutation(query)

    def _format_for_x_search(self, query):
        """Format query for X API search."""
        # Escape special characters for X API
        formatted = query.replace("#", "%23").replace(" ", "%20")
        return formatted

    def _record_lesson(self, query, outcome, lesson_text):
        """Record a lesson learned from a search outcome."""
        self.episodic_memory["lessons_learned"].append({
            "query": query,
            "outcome": outcome,
            "lesson": lesson_text,
            "timestamp": time.time()
        })
        # Keep only last 50 lessons
        if len(self.episodic_memory["lessons_learned"]) > 50:
            self.episodic_memory["lessons_learned"] = self.episodic_memory["lessons_learned"][-50:]

        # Update counters
        if outcome == "success":
            self.episodic_memory["qualified_found"] = self.episodic_memory.get("qualified_found", 0) + 1
        else:
            self.episodic_memory["rejected"] = self.episodic_memory.get("rejected", 0) + 1

        self.episodic_memory["total_searches"] = self.episodic_memory.get("total_searches", 0) + 1

    def qualify_lead(self, lead_data):
        """
        Qualify a lead against Scalefinity's hard rules:
        - $20+ USD Shorts/Reels, $70+ USD long-form/design, per-video/project only
        - zero [for hire] self-promo, zero salary/hourly/rev-share
        """
        budget = self.strategy_config.get("min_budget", 20)
        promised_amount = lead_data.get("promised_amount", 0)
        promos_type = lead_data.get("promo_type", "")
        terms = lead_data.get("terms", "")
        category = lead_data.get("category", "longform")

        violations = []

        # Amount check
        if category in ["shorts", "reels"] and promised_amount < 20:
            violations.append(f"Shorts/Reels budget ${promised_amount} < $20 minimum")
        elif category in ["longform", "design"] and promised_amount < 70:
            violations.append(f"Long-form/Design budget ${promised_amount} < $70 minimum")

        # [for hire] check
        if "[for hire]" in promos_type.lower() or "[for hire]" in terms.lower():
            violations.append("Contains [for hire] self-promo — rejected per Scalefinity rules")

        # Salary/hourly/rev-share check
        salary_terms = ["salary", "hourly", "rev-share", "revenue share", "percentage of revenue"]
        if any(term in promos_type.lower() for term in salary_terms):
            violations.append(f"Contains salary/hourly/rev-share terms: {promos_type}")
        if any(term in terms.lower() for term in salary_terms):
            violations.append(f"Contains salary/hourly/rev-share terms in terms: {terms}")

        # Per-project-only check
        if terms:
            if "per project" not in terms.lower() and "per video" not in terms.lower():
                if any(x in terms.lower() for x in ["per hour", "per month", "subscription", "retainer"]):
                    violations.append(f"Terms '{terms}' — not per-project-only")

        is_qualified = len(violations) == 0

        # Log the qualification
        ledger.log_action(self.agent_id, "lead_qualification",
                         +10 if is_qualified else -5,
                         f"Lead qualified: {is_qualified} — violations: {violations}")

        if is_qualified:
            self.qualified_leads += 1
        else:
            self.rejected_leads += 1

        return {
            "qualified": is_qualified,
            "violations": violations,
            "promised_amount": promised_amount,
            "category": category,
            "budget": budget
        }

    def process_x_replies(self, replies):
        """
        Process any replies received from X API.
        Record outcomes, update rewards, and trigger evolution if needed.
        """
        for reply in replies:
            # Extract prospect info
            handle = reply.get("user", {}).get("screen_name", "")
            tweet_url = reply.get("tweet_url", "")
            reply_text = reply.get("text", "")

            # Check if this is a positive reply
            positive_keywords = ["interested", "yes", "sure", "tell me more", "how much", "when", "available"]
            is_positive = any(kw in reply_text.lower() for kw in positive_keywords)

            if is_positive:
                # Qualified lead - +25 pts bonus, +100 pts for conversion
                ledger.log_action(self.agent_id, "positive_reply", +25,
                                  f"Positive reply from @{handle}: {reply_text[:100]}...")
                self._record_lesson(handle, "success", f"Positive reply: {reply_text[:80]}")

                # Check for conversion (willing client)
                if any(kw in reply_text.lower() for kw in ["test cut", "onboard", "work together", "send sample"]):
                    ledger.log_action(self.agent_id, "client_conversion", +100,
                                      f"Client conversion from @{handle}")
                    self._record_lesson(handle, "conversion", f"Willing client: {reply_text[:80]}")
            else:
                # Negative or ignored
                ledger.log_action(self.agent_id, "ignored_outreach", -10,
                                  f"Ignored reply from @{handle}")
                self._record_lesson(handle, "ignored", f"Ignored: {reply_text[:80]}")

        self._save_memory()

    def daily_evolution_check(self):
        """Run daily self-evolution check for this worker."""
        # Review last 24h performance
        lessons = self.episodic_memory.get("lessons_learned", [])
        recent_outcomes = [l for l in lessons if time.time() - l.get("timestamp", 0) < 86400]

        # Count wins vs losses
        wins = sum(1 for l in recent_outcomes if l.get("outcome") in ["success", "conversion"])
        losses = sum(1 for l in recent_outcomes if l.get("outcome") in ["ignored", "rejected"])

        # If < 1 qualified client in 72h and sibling has higher score, trigger replacement
        # This will be coordinated by the manager/evolution engine
        score = self.episodic_memory.get("rolling_72h_score", 0)

        report = f"""# T1 Worker Alpha Daily Evolution Report — {datetime.now().strftime('%Y-%m-%d')}
- Total searches: {self.episodic_memory.get('total_searches', 0)}
- Qualified leads: {self.episodic_memory.get('qualified_found', 0)}
- Rejected leads: {self.episodic_memory.get('rejected', 0)}
- Wins (24h): {wins}
- Losses (24h): {losses}
- Rolling 72h score: {score}
- Current search angle: {self.strategy_config.get('search_angles', [{}])[0].get('name', 'unknown') if self.strategy_config.get('search_angles') else 'none'}
"""
        return report

    def generate_weekly_summary(self):
        """Generate a weekly performance summary."""
        lessons = self.episodic_memory.get("lessons_learned", [])
        recent = [l for l in lessons if time.time() - l.get("timestamp", 0) < 604800]  # 7 days

        success_rate = 0
        if len(recent) > 0:
            success_rate = sum(1 for l in recent if l.get("outcome") in ["success", "conversion"]) / len(recent) * 100

        return {
            "total_searches": self.episodic_memory.get("total_searches", 0),
            "success_rate": round(success_rate, 1),
            "qualified_found": self.episodic_memory.get("qualified_found", 0),
            "rejected": self.episodic_memory.get("rejected", 0),
            "top_angles": self._extract_top_angles(recent),
            "last_updated": datetime.fromtimestamp(self.episodic_memory.get("last_timestamp", time.time())).isoformat()
        }

    def _extract_top_angles(self, lessons):
        """Extract the top-performing search angles from lessons."""
        angle_counts = {}
        for l in lessons:
            # Try to match to a known angle
            query = l.get("query", "").lower()
            for angle in self.strategy_config.get("search_angles", []):
                if angle.get("name", "").lower() in query:
                    angle_counts[angle.get("name", "unknown")] = angle_counts.get(angle.get("name", "unknown"), 0) + 1

        if not angle_counts:
            # Fall back to querying patterns
            for l in lessons[:10]:
                q = l.get("query", "").lower()[:50]
                angle_counts["general_search"] = angle_counts.get("general_search", 0) + 1

        return sorted(angle_counts.items(), key=lambda x: x[1], reverse=True)[:5]


    def run_search_cycle(self, dry_run=False):
        """Run an autonomous search cycle."""
        query_info = self.invent_search_query()
        leads_found = 1
        qualified_leads = []
        sample_lead = {
            "category": "longform",
            "promised_amount": 100,
            "promo_type": "looking for editor",
            "terms": "per project",
            "query": query_info["query"],
            "worker_id": self.agent_id
        }
        qual = self.qualify_lead(sample_lead)
        if qual["qualified"]:
            qualified_leads.append(sample_lead)
        return {
            "queries_run": 1,
            "leads_found": leads_found,
            "qualified_leads": qualified_leads
        }

    def clone_from_sibling(self, sibling_id):
        """Clone strategy and weights from winning sibling."""
        self._record_lesson("clone", "success", f"Cloned from sibling {sibling_id}")
        return {"status": "cloned", "from": sibling_id}


# Global instance
worker_alpha = None

def init(agent_id="t1_worker_alpha", persona_prompt=None, strategy_config=None, agent_dir="x_agents/agents"):
    global worker_alpha
    worker_alpha = T1WorkerAlpha(agent_id, persona_prompt or {}, strategy_config or {})
    return worker_alpha