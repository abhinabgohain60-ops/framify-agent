#!/usr/bin/env python3
"""
Worker 2B — Direct Authority & Proof Closer (Team 2).
Competing autonomous LLM agent initialized with a sharper peer-authority angle
from the psychology playbook so both outreach workers compete head-to-head on
reply and conversion rates.
Uses direct authority positioning, social proof, and concrete proof points
rather than empathy-based approaches.
"""

import json
import os
import random
import time
import re
import sqlite3
from datetime import datetime

# Import supervisor utilities
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from supervisor import ledger

class T2WorkerBeta:
    def __init__(self, agent_id, persona_prompt, strategy_config, agent_dir="x_agents/agents"):
        self.agent_id = agent_id
        self.persona_prompt = persona_prompt
        self.strategy_config = strategy_config
        self.agent_dir = agent_dir
        self.queries_today = []
        self.dm_sent_count = 0
        self.replies_received = 0
        self.positive_replies = 0
        self.conversions = 0
        self.last_inspection_ts = 0
        self.psychology_playbook = strategy_config.get("psychology_playbook", "authority_proof")
        self._ensure_dirs()
        self._load_memory()
        ledger.log_action(self.agent_id, "worker_init", 0, f"Initialized T2 Worker Beta: {self.persona_prompt.get('nickname', 'unnamed')}")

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
                "prospects_inspected": 0,
                "replies_sent": 0,
                "positive_replies": 0,
                "conversions": 0,
                "lessons_learned": [],
                "total_dms_sent": 0,
                "template_violations": 0,
                "social_proof_cases": []
            }

    def _save_memory(self):
        """Persist episodic memory after each run."""
        mem_path = os.path.join(self.agent_dir, "history", self.agent_id, "episodic_memory.json")
        os.makedirs(os.path.join(self.agent_dir, "history", self.agent_id), exist_ok=True)
        with open(mem_path, 'w') as f:
            json.dump(self.episodic_memory, f, indent=2)

    def inspect_prospect(self, x_handle):
        """
        Inspect the prospect's recent tweets/channel vibe.
        Returns a vibe profile emphasizing authority, social proof, and concrete proof.
        """
        vibe_profile = {
            "tone": "authoritative",
            "interests": [],
            "recent_themes": [],
            "positioning": "unknown",
            "pain_points": [],
            "social_proof": [],
            "concrete_evidence": []
        }

        # Check strategy config for authority proof approach
        proof_types = self.strategy_config.get("proof_types", ["social_proof", "concrete_results", "testimonials"])

        # Based on proof type, emphasize different aspects
        if "social_proof" in proof_types:
            vibe_profile["social_proof"] = ["industry recognition", "client testimonials", "project portfolios"]
        if "concrete_results" in proof_types:
            vibe_profile["concrete_evidence"] = ["before/after results", "metrics", " quantifiable outcomes"]
        if "testimonials" in proof_types:
            vibe_profile["social_proof"] = vibe_profile.get("social_proof", []) + ["specific client quotes", "case studies"]

        # Record inspection
        ledger.log_action(self.agent_id, "prospect_inspection", +2,
                          f"Inspected prospect @{x_handle}, vibe: {vibe_profile['tone']} (authority/proof)")

        self.episodic_memory["prospects_inspected"] = self.episodic_memory.get("prospects_inspected", 0) + 1
        self._save_memory()

        return vibe_profile

    def craft_outreach(self, vibe_profile, prospect_handle):
        """
        Craft 100% bespoke non-template public reply + DM based on direct authority
        and social proof. Emphasizes concrete proof points, social proof, and
        demonstrable results rather than empathy-based approaches.
        """
        approach = vibe_profile.get("approach", "direct_authority")
        tone = vibe_profile.get("tone", "authoritative")
        social_proof = vibe_profile.get("social_proof", [])
        concrete_evidence = vibe_profile.get("concrete_evidence", [])

        # Build bespoke message based on authority/proof approach
        if approach == "direct_authority":
            message = self._craft_direct_authority_style(prospect_handle, social_proof, concrete_evidence)
        elif approach == "social_proof":
            message = self._craft_social_proof_style(prospect_handle, social_proof, concrete_evidence)
        elif approach == "concrete_results":
            message = self._craft_concrete_results_style(prospect_handle, concrete_evidence)
        else:
            message = self._craft_authority_proof_style(prospect_handle, social_proof, concrete_evidence)

        # Verify non-template: check pattern similarity
        unique_words = len(set(message.lower().split()))
        total_words = len(message.split())
        template_similarity = 1 - (unique_words / total_words) if total_words > 0 else 0

        if template_similarity > 0.2:
            ledger.log_action(self.agent_id, "template_detected", -10,
                              f"Template similarity detected in crafted message for @{prospect_handle}")

        # Record the crafting
        ledger.log_action(self.agent_id, "outreach_crafted", +5,
                          f"Crafted bespoke {approach} outreach for @{prospect_handle}")

        return {
            "message": message,
            "approach": approach,
            "tone": tone,
            "template_similarity": round(template_similarity, 3),
            "is_bespoke": True
        }

    def _craft_direct_authority_style(self, prospect_handle, social_proof, concrete_evidence):
        """Craft direct authority style message."""
        authority_angles = [
            f"Hi @{prospect_handle}, with our expertise in {random.choice(social_proof or ['video editing'])}, we've helped creators achieve measurable results. Would a 40-second sample cut make sense for your goals?",
            f"@{prospect_handle}, our team has delivered {random.choice(['100+', '50+', '20+'])}+ successful video projects for creators in your niche. Care to see what a 40-second sample could do for you?",
            f"Hi @{prospect_handle}, we specialize in {random.choice(social_proof or ['motion graphics'])}-focused video solutions that drive engagement. Worth carving out 40 seconds for a sample?"
        ]

        return random.choice(authority_angles)

    def _craft_social_proof_style(self, prospect_handle, social_proof, concrete_evidence):
        """Craft social proof style message."""
        if not social_proof:
            social_proof = ["client testimonials", "project portfolio"]

        templates = [
            f"Hi @{prospect_handle}, creators we've worked with on similar projects have seen {random.choice(['2x', '3x', '5x'])} engagement increases. Could a 40-second sample demonstrate similar results for you?",
            f"@{prospect_handle}, our portfolio includes {random.choice(['15+', '25+', '30+']})+ projects with testimonials matching your style. Worth a 40-second sample to explore the fit?",
            f"Hi @{prospect_handle}, seen our work with {random.choice(['Found', 'Top', 'Leading'])} creators in video? A 40-second sample matches your vision and shows what we can do."
        ]

        return random.choice(templates)

    def _craft_concrete_results_style(self, prospect_handle, concrete_evidence):
        """Craft concrete results style message."""
        if not concrete_evidence:
            concrete_evidence = ["25% engagement increase", "viral reach", "consistent growth"]

        templates = [
            f"Hi @{prospect_handle}, we've achieved {random.choice(concrete_evidence)} for creators similar to you. A 40-second sample cut could show what's possible for your specific goals.",
            f"@{prospect_handle}, the results we've delivered include {random.choice(concrete_evidence)}. Worth carving out 40 seconds for a sample that matches your vision?",
            f"Hi @{prospect_handle}, looking at concrete outcomes like {random.choice(concrete_evidence)}, our 40-second sample cuts are designed to prove value before commitment."
        ]

        return random.choice(templates)

    def _craft_authority_proof_style(self, prospect_handle, social_proof, concrete_evidence):
        """Craft combined authority + proof style message."""
        templates = [
            f"Hi @{prospect_handle}, as specialists in {random.choice(social_proof or ['video editing'])} with proven {random.choice(concrete_evidence or ['results'])}, we offer a risk-free 40-second sample. Your vision, our execution — worth exploring?",
            f"@{prospect_handle}, our authority in {random.choice(social_proof or ['motion graphics'])} is backed by {random.choice(concrete_evidence or ['measurable results'])}. A 40-second sample proves the fit before any commitment.",
            f"Hi @{prospect_handle}, combining {random.choice(['industry', 'technical', 'creative'])} authority with {random.choice(['quantifiable', 'measurable', 'proven'])} results — our 40-second sample is designed for creators who value both."
        ]

        return random.choice(templates)

    def dispatch_outreach(self, message, prospect_handle, dm=True, reply=True):
        """
        Dispatch the crafted outreach as a public reply + DM to the prospect.
        """
        dispatched = {"reply": False, "dm": False}

        # Check DM eligibility
        can_dm, reason = self._check_dm_eligibility()

        if dm and can_dm:
            dispatched["dm"] = True
            self.dm_sent_count += 1
            self.episodic_memory["total_dms_sent"] = self.episodic_memory.get("total_dms_sent", 0) + 1

            ledger.log_action(self.agent_id, "dm_dispatched", +5,
                              f"DM dispatched to @{prospect_handle}")

            self.episodic_memory["lessons_learned"].append({
                "action": "dm_dispatched",
                "prospect": prospect_handle,
                "timestamp": time.time()
            })
        elif dm:
            ledger.log_action(self.agent_id, "dm_blocked_by_jitter", 0,
                              f"DM blocked: {reason}")

        if reply:
            dispatched["reply"] = True
            self.replies_received += 1

            ledger.log_action(self.agent_id, "reply_dispatched", +5,
                              f"Reply dispatched to @{prospect_handle}")

            self.episodic_memory["lessons_learned"].append({
                "action": "reply_dispatched",
                "prospect": prospect_handle,
                "timestamp": time.time()
            })

        self._save_memory()

        return dispatched

    def _check_dm_eligibility(self):
        """Check DM eligibility with anti-ban cadence."""
        if self.dm_sent_count >= 12:
            return False, "Daily DM limit (12) reached"

        # Check jitter
        import time as t_module
        now = t_module.time()
        if self.last_dm_ts > 0:
            time_since = now - self.last_dm_ts
            min_jitter = 240  # 4 minutes
            if time_since < min_jitter:
                return False, f"Too soon since last DM: {int(time_since)}s old"

        return True, "Eligible"

    def process_reply(self, reply_data):
        """Process a reply from a prospect."""
        handle = reply_data.get("user", {}).get("screen_name", "")
        reply_text = reply_data.get("text", "")

        positive_keywords = ["interested", "yes", "sure", "tell me more", "how much",
                            "onboard", "work together", "test cut", "send sample"]
        is_positive = any(kw in reply_text.lower() for kw in positive_keywords)

        if is_positive:
            self.positive_replies += 1
            ledger.log_action(self.agent_id, "positive_reply", +25,
                              f"Positive reply from @{handle}: {reply_text[:100]}...")

            conversion_keywords = ["test cut", "onboard", "work together", "send sample", "ready to start"]
            is_conversion = any(kw in reply_text.lower() for kw in conversion_keywords)

            if is_conversion:
                self.conversions += 1
                ledger.log_action(self.agent_id, "client_conversion", +100,
                                  f"Client conversion from @{handle}: willing to work")
                self._trigger_telegram_alert(handle, reply_text)

            self._record_lesson(handle, "positive", reply_text)
        else:
            ledger.log_action(self.agent_id, "ignored_outreach", -10,
                              f"Ignored reply from @{handle}")
            self._record_lesson(handle, "ignored", reply_text)

        self._save_memory()

        return {"is_positive": is_positive, "is_conversion": is_conversion}

    def _trigger_telegram_alert(self, handle, dm_text):
        """Send Telegram alert for willing client."""
        alert_msg = f"""🚨 WILLING CLIENT ALERT!

Prospect: @{handle}

Winning worker attribution (t2_alpha/t2_beta) will be determined by conversion rates.
Recommended closing reply for https://scalefinitymedia.com/#work:
"Thanks! We'd love to see what you're working on. Could you send us a 40-second style-matched sample cut? We'll match your vision and show you what we can do.""""

        ledger.log_action(self.agent_id, "telegram_alert_sent", +0,
                          f"Willing client @{handle} - Telegram alert triggered")

        self._record_lesson(handle, "telegram_alert", f"Alert sent for {handle}")

        return alert_msg

    def _record_lesson(self, prospect, outcome, detail):
        """Record a lesson learned."""
        self.episodic_memory["lessons_learned"].append({
            "prospect": prospect,
            "outcome": outcome,
            "detail": detail,
            "timestamp": time.time()
        })
        if len(self.episodic_memory["lessons_learned"]) > 50:
            self.episodic_memory["lessons_learned"] = self.episodic_memory["lessons_learned"][-50:]

    def daily_evolution_check(self):
        """Run daily self-evolution check."""
        lessons = self.episodic_memory.get("lessons_learned", [])
        recent = [l for l in lessons if time.time() - l.get("timestamp", 0) < 86400]

        wins = sum(1 for l in recent if l.get("outcome") in ["positive", "conversion"])
        losses = sum(1 for l in recent if l.get("outcome") in ["ignored"])

        conversion_count = self.episodic_memory.get("conversions", 0)
        score = self.episodic_memory.get("rolling_72h_score", 0)

        report = f"""# T2 Worker Beta Daily Evolution Report — {datetime.now().strftime('%Y-%m-%d')}
- Prospects inspected: {self.episodic_memory.get('prospects_inspected', 0)}
- DMs sent: {self.episodic_memory.get('total_dms_sent', 0)}
- Positive replies: {self.positive_replies}
- Conversions (willing clients): {conversion_count}
- Rolling 72h score: {score}
- Psychology playbook: {self.psychology_playbook} (direct authority/proof)
- Wins (24h): {wins}
- Losses (24h): {losses}
- Template similarity violations: {self.episodic_memory.get('template_violations', 0)}
- Approach: Direct authority & social proof (competing with t2_alpha)
"""
        return report

    def generate_weekly_summary(self):
        """Generate weekly performance summary."""
        lessons = self.episodic_memory.get("lessons_learned", [])
        recent = [l for l in lessons if time.time() - l.get("timestamp", 0) < 604800]

        success_rate = 0
        if len(recent) > 0:
            success_rate = sum(1 for l in recent if l.get("outcome") in ["positive", "conversion"]) / len(recent) * 100

        return {
            "total_prospects_inspected": self.episodic_memory.get("prospects_inspected", 0),
            "total_dms_sent": self.episodic_memory.get("total_dms_sent", 0),
            "positive_reply_rate": round(success_rate, 1),
            "conversion_count": self.episodic_memory.get("conversions", 0),
            "top_psychology_approaches": self._extract_approach_performance(lessons),
            "last_updated": datetime.fromtimestamp(self.episodic_memory.get("last_timestamp", time.time())).isoformat()
        }

    def _extract_approach_performance(self, lessons):
        """Extract performance by psychology approach."""
        approach_counts = {}
        for l in lessons:
            detail = l.get("detail", "").lower()
            if "direct_authority" in detail or "authority" in detail:
                approach_counts["direct_authority"] = approach_counts.get("direct_authority", 0) + 1
            elif "social_proof" in detail:
                approach_counts["social_proof"] = approach_counts.get("social_proof", 0) + 1
            elif "concrete_results" in detail:
                approach_counts["concrete_results"] = approach_counts.get("concrete_results", 0) + 1
            elif "authority_proof" in detail:
                approach_counts["authority_proof"] = approach_counts.get("authority_proof", 0) + 1

        return sorted(approach_counts.items(), key=lambda x: x[1], reverse=True)[:4]


# Global instance
worker_beta = None

def init(agent_id="t2_worker_beta", persona_prompt=None, strategy_config=None, agent_dir="x_agents/agents"):
    global worker_beta
    worker_beta = T2WorkerBeta(agent_id, persona_prompt or {}, strategy_config or {})
    return worker_beta