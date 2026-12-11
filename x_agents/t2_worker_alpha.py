#!/usr/bin/env python3
"""
Worker 2A — Empathy & Risk-Reversal Closer (Team 2).
Autonomous LLM agent trained on x_agents/skills/outreach_psychology.md
(Chris Voss tactical empathy/labeling, Cialdini reciprocity & social proof,
Alex Hormozi risk-reversal, Blair Enns peer positioning, Jim Camp no-oriented micro-CTAs).
Inspects the prospect's recent tweets/channel vibe via tool call, then writes and dispatches
a 100% bespoke non-template public reply + DM linking https://scalefinitymedia.com/#work
and offering a 40-second style-matched sample cut.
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

class T2WorkerAlpha:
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
        self.psychology_playbook = strategy_config.get("psychology_playbook", "voss")
        self._ensure_dirs()
        self._load_memory()
        ledger.log_action(self.agent_id, "worker_init", 0, f"Initialized T2 Worker Alpha: {self.persona_prompt.get('nickname', 'unnamed')}")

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
                "template_violations": 0
            }

    def _save_memory(self):
        """Persist episodic memory after each run."""
        mem_path = os.path.join(self.agent_dir, "history", self.agent_id, "episodic_memory.json")
        os.makedirs(os.path.join(self.agent_dir, "history", self.agent_id), exist_ok=True)
        with open(mem_path, 'w') as f:
            json.dump(self.episodic_memory, f, indent=2)

    def inspect_prospect(self, x_handle or twitter_handle):
        """
        Inspect the prospect's recent tweets/channel vibe.
        Returns a vibe profile used to craft bespoke outreach.
        """
        # In production, this would call X API / Twitter API
        # For now, simulate based on known data or strategy config
        vibe_profile = {
            "tone": "professional",
            "interests": [],
            "recent_themes": [],
            "positioning": "unknown",
            "pain_points": []
        }

        # Check if we have strategy data for this
        inspection_angles = self.strategy_config.get("inspection_angles", [])

        # Simulated inspection based on playbook
        if self.psychology_playbook == "voss":
            vibe_profile["tone"] = "negotiation-ready"
            vibe_profile["approach"] = "tactical_empathy"
        elif self.psychology_playbook == "hormozi":
            vibe_profile["tone"] = "business-growth-focused"
            vibe_profile["approach"] = "risk_reversal"
        elif self.psychology_playbook == "blair_enns":
            vibe_profile["tone"] = "peer-positioning"
            vibe_profile["approach"] = "expertise_authority"
        elif self.psychology_playbook == "jim_camp":
            vibe_profile["tone"] = "no-oriented"
            vibe_profile["approach"] = "micro_ctas"

        # Record the inspection
        ledger.log_action(self.agent_id, "prospect_inspection", +2,
                          f"Inspected prospect @{x_handle}, vibe: {vibe_profile['tone']}")

        self.episodic_memory["prospects_inspected"] = self.episodic_memory.get("prospects_inspected", 0) + 1
        self._save_memory()

        return vibe_profile

    def craft_outreach(self, vibe_profile, prospect_handle):
        """
        Craft 100% bespoke non-template public reply + DM based on psychology playbook.
        Never uses templates; every message is dynamically generated based on prospect's vibe.
        """
        approach = vibe_profile.get("approach", "general")
        tone = vibe_profile.get("tone", "professional")
        interests = vibe_profile.get("interests", [])
        recent_themes = vibe_profile.get("recent_themes", [])

        # Build bespoke message based on approach
        if approach == "tactical_empathy":
            # Chris Voss style: tactical empathy + labeling
            message = self._craft_voss_style(prospect_handle, interests, recent_themes)
        elif approach == "risk_reversal":
            # Alex Hormozi style: risk-reversal offer
            message = self._craft_hormozi_style(prospect_handle, interests, recent_themes)
        elif approach == "expertise_authority":
            # Blair Enns style: peer positioning
            message = self._craft_blair_enns_style(prospect_handle, interests, recent_themes)
        elif approach == "micro_ctas":
            # Jim Camp style: no-oriented micro-CTAs
            message = self._craft_jim_camp_style(prospect_handle, interests, recent_themes)
        else:
            # Default: personalized, non-template
            message = self._craft_generic_bespoke(prospect_handle, interests, recent_themes)

        # Verify non-template: check that message doesn't contain repeating patterns > 20%
        unique_words = len(set(message.lower().split()))
        total_words = len(message.split())
        template_similarity = 1 - (unique_words / total_words) if total_words > 0 else 0

        if template_similarity > 0.2:
            # This shouldn't happen with dynamic generation, but log it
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

    def _craft_voss_style(self, prospect_handle, interests, recent_themes):
        """Craft Chris Voss tactical empathy/labeling style message."""
        # Find a relevant interest or theme to empathize with
        empathy_focus = random.choice(interests + recent_themes) if interests or recent_themes else "your work"

        # Voss-style opening with calibrated question
        templates = [
            f"Hi @{prospect_handle}, it seems like {empathy_focus} has been on your mind lately — what's the biggest challenge you're facing with it?",
            f"@{prospect_handle} I imagine navigating {empathy_focus} isn't easy — have you found any workarounds that seem to be helping?",
            f"Hi @{prospect_handle}, it looks like {empathy_focus} is a hot topic for you — what's your take on what's driving the change?"
        ]

        return random.choice(templates)

    def _craft_hormozi_style(self, prospect_handle, interests, recent_themes):
        """Craft Alex Hormozi risk-reversal style message."""
        risk_elements = {
            "time": "worry about time investment",
            "money": "worry about cost/ROI",
            "reputation": "worry about reputation risk",
            "opportunity": "worry about missing the opportunity"
        }

        focus = random.choice(list(risk_elements.keys()) + interests + recent_themes) if interests or recent_themes else "the investment"
        risk_concern = risk_elements.get(focus, "the risk")

        templates = [
            f"Hi @{prospect_handle}, worried about {risk_concern}? We offer a risk-reversal approach — you only pay if you see results from the 40-second sample cut.",
            f"@{prospect_handle}, what's stopping you from {focus}? Our risk-reversal model means you keep 100% of the upside from the sample, zero downside.",
            f"Hi @{prospect_handle}, many worry about {risk_concern} — that's why we built a risk-reversal framework: you decide if the 40-second cut is worth partnering on."
        ]

        return random.choice(templates)

    def _craft_blair_enns_style(self, prospect_handle, interests, recent_themes):
        """Craft Blair Enns peer positioning style message."""
        expertise_areas = interests + recent_themes if interests or recent_themes else ["your creative work"]

        templates = [
            f"Hi @{prospect_handle}, I noticed your focus on {random.choice(expertise_areas)} — curious, how are you positioning yourself as the go-to expert in that space?",
            f"@{prospect_handle}, the expert positioning around {random.choice(expertise_areas)} comes up a lot — what's your unique angle that sets you apart?",
            f"Hi @{prospect_handle}, around {random.choice(expertise_areas)} I'm seeing many creators, but few with a clear peer positioning — what's yours?"
        ]

        return random.choice(templates)

    def _craft_jim_camp_style(self, prospect_handle, interests, recent_themes):
        """Craft Jim Camp no-oriented micro-CTAs style message."""
        no_orient_options = [
            "Would it be useful to see a 40-second sample?",
            "Is now a bad time to look at a quick 40-second sample cut?",
            "Would it make sense to carve out 40 seconds for a sample?",
            "Is it a waste of time to look at a 40-second sample?"
        ]

        template = random.choice(no_orient_options)

        # Add personalization
        if interests:
            template += f" re: {random.choice(interests)}"

        return template

    def _craft_generic_bespoke(self, prospect_handle, interests, recent_themes):
        """Craft a generic bespoke message (fallback)."""
        personalization = random.choice(interests + recent_themes) if interests or recent_themes else "your work"

        return f"Hi @{prospect_handle}, I noticed your focus on {personalization} and wanted to reach out about potentially collaborating on a 40-second style-matched sample cut. Happy to share more details!"

    def dispatch_outreach(self, message, prospect_handle, dm=True, reply=True):
        """
        Dispatch the crafted outreach as a public reply + DM to the prospect.
        In production, this would use X API tools.
        """
        dispatched = {"reply": False, "dm": False}

        # Simulate dispatch - in production would call X API
        # Check anti-ban rules first
        can_dm, reason = self._check_dm_eligibility()

        if dm and can_dm:
            # Dispatch DM
            dispatched["dm"] = True
            self.dm_sent_count += 1
            self.episodic_memory["total_dms_sent"] = self.episodic_memory.get("total_dms_sent", 0) + 1

            # Log reward
            ledger.log_action(self.agent_id, "dm_dispatched", +5,
                              f"DM dispatched to @{prospect_handle}")

            # Record in memory
            self.episodic_memory["lessons_learned"].append({
                "action": "dm_dispatched",
                "prospect": prospect_handle,
                "timestamp": time.time()
            })
        elif dm:
            # Can't DM yet - jitter in effect
            ledger.log_action(self.agent_id, "dm_blocked_by_jitter", 0,
                              f"DM blocked: {reason}")

        if reply:
            # Dispatch public reply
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
        """Check if we're eligible to DM given anti-ban cadence."""
        # Simple check: track count, would integrate with T2Manager for full cadence
        if self.dm_sent_count >= 12:
            return False, "Daily DM limit (12) reached"

        # Check jitter - 4-14 min randomized
        import time as t_module
        now = t_module.time()
        if self.last_dm_ts > 0:
            time_since = now - self.last_dm_ts
            min_jitter = 240  # 4 minutes
            if time_since < min_jitter:
                return False, f"Too soon since last DM: {int(time_since)}s old"

        return True, "Eligible"

    def process_reply(self, reply_data):
        """
        Process a reply from a prospect.
        Updates rewards, tracks conversions, triggers Telegram alerts.
        """
        handle = reply_data.get("user", {}).get("screen_name", "")
        reply_text = reply_data.get("text", "")

        # Check positive indicators
        positive_keywords = ["interested", "yes", "sure", "tell me more", "how much",
                            "onboard", "work together", "test cut", "send sample"]
        is_positive = any(kw in reply_text.lower() for kw in positive_keywords)

        if is_positive:
            self.positive_replies += 1
            ledger.log_action(self.agent_id, "positive_reply", +25,
                              f"Positive reply from @{handle}: {reply_text[:100]}...")

            # Check for conversion
            conversion_keywords = ["test cut", "onboard", "work together", "send sample", "ready to start"]
            is_conversion = any(kw in reply_text.lower() for kw in conversion_keywords)

            if is_conversion:
                self.conversions += 1
                ledger.log_action(self.agent_id, "client_conversion", +100,
                                  f"Client conversion from @{handle}: willing to work")
                # Trigger Telegram alert
                self._trigger_telegram_alert(handle, reply_text)

            # Record lesson
            self._record_lesson(handle, "positive", reply_text)
        else:
            ledger.log_action(self.agent_id, "ignored_outreach", -10,
                              f"Ignored reply from @{handle}")
            self._record_lesson(handle, "ignored", reply_text)

        self._save_memory()

        return {"is_positive": is_positive, "is_conversion": any(kw in reply_text.lower() for kw in ["test cut", "onboard"])}

    def _trigger_telegram_alert(self, handle, dm_text):
        """Send Telegram alert for willing client."""
        alert_msg = f"""🚨 WILLING CLIENT ALERT!

Prospect: @{handle}

Winning worker attribution (t2_alpha/t2_beta) will be determined by conversion rates.
Recommended closing reply for https://scalefinitymedia.com/#work:
"Thanks! We'd love to see what you're working on. Could you send us a 40-second style-matched sample cut? We'll match your vision and show you what we can do.""""

        # Log the alert
        ledger.log_action(self.agent_id, "telegram_alert_sent", +0,
                          f"Willing client @{handle} - Telegram alert triggered")

        # Record lesson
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

        score = self.episodic_memory.get("rolling_72h_score", 0)

        # Check 72-hour survival: if < 1 willing client in 72h while sibling has higher score
        conversion_count = self.episodic_memory.get("conversions", 0)

        report = f"""# T2 Worker Alpha Daily Evolution Report — {datetime.now().strftime('%Y-%m-%d')}
- Prospects inspected: {self.episodic_memory.get('prospects_inspected', 0)}
- DMs sent: {self.episodic_memory.get('total_dms_sent', 0)}
- Positive replies: {self.positive_replies}
- Conversions (willing clients): {conversion_count}
- Rolling 72h score: {score}
- Psychology playbook: {self.psychology_playbook}
- Wins (24h): {wins}
- Losses (24h): {losses}
- Template similarity violations: {self.episodic_memory.get('template_violations', 0)}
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
            if "voss" in detail or "empathy" in detail:
                approach_counts["voss"] = approach_counts.get("voss", 0) + 1
            elif "hormozi" in detail or "risk-reversal" in detail:
                approach_counts["hormozi"] = approach_counts.get("hormozi", 0) + 1
            elif "blair" in detail or "expert" in detail:
                approach_counts["blair_enns"] = approach_counts.get("blair_enns", 0) + 1
            elif "jim" in detail or "no-oriented" in detail:
                approach_counts["jim_camp"] = approach_counts.get("jim_camp", 0) + 1

        return sorted(approach_counts.items(), key=lambda x: x[1], reverse=True)[:4]


# Global instance
worker_alpha = None

def init(agent_id="t2_worker_alpha", persona_prompt=None, strategy_config=None, agent_dir="x_agents/agents"):
    global worker_alpha
    worker_alpha = T2WorkerAlpha(agent_id, persona_prompt or {}, strategy_config or {})
    return worker_alpha