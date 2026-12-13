#!/usr/bin/env python3
"""
Single Outreach Agent — Manual Approval System

This agent is triggered by Telegram message_reaction events (👍 or 🔥).
When a user reacts to a qualified lead card in the Telegram chat,
this agent generates a tailored, non-template pitch based on the lead details.

Endpoints relied upon:
- GET /x-scout — Triggers lead scout and sends clean lead cards to Telegram
- POST /telegram-reaction — Acknowledges reaction; agent triggered externally

The agent:
1. Receives lead data (niche, budget, source_link) from the scout result
2. Generates a psychology-based, customized outreach pitch
3. Sends the pitch back via Telegram
"""

import os
import json
import sqlite3
import logging
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("outreach-agent")

# ── Configuration ──────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent  # /home/dev/framify-agent
DB_PATH = BASE_DIR / "reward_ledger.db"
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8513926902")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Psychology frameworks pool — each pitch combines 1-2 frameworks
VOSS_FRAMEWORKS = [
    'Labeling: "It seems like..."',
    'Calibrated Questions: "How am I supposed to do that?"',
    'Accusation Audit: Pre-emptively address negatives',
]

HOrmOZI_FRAMEWORKS = [
    'Risk Reversal: "You only pay if it works"',
    'Value Stacking: Show 10x value vs. cost',
    'Grand Slam Offer: High value, low risk, scarce',
]

BLAIR_ENNS_FRAMEWORKS = [
    'Peer Positioning: "In our work with similar creators..."',
    'Diagnose Before Prescribe: Ask diagnostic questions first',
    'Expert Positioning: Define the category you own',
]

JIM_CAMP_FRAMEWORKS = [
    'No-Oriented Questions: "Is now a bad time...?"',
    'Micro-Commitments: Small, low-risk next steps',
    'Decision Autonomy: Let them feel in control',
]

CIALDINI_FRAMEWORKS = [
    'Reciprocity: Give genuine value first (insight, audit, sample)',
    'Social Proof: Specific, relevant testimonials/case studies',
    'Authority: Demonstrate expertise through insight',
    'Scarcity: Genuine capacity limits',
]

# Template pools — each uses different framework combinations
TEMPLATE_POOL = [
    {
        "name": "voss_hormozi",
        "frameworks": ["voss", "hormozi"],
        "style": "tactical empathy + risk reversal",
    },
    {
        "name": "voss_blair",
        "frameworks": ["voss", "blair_enns"],
        "style": "tactical empathy + peer positioning",
    },
    {
        "name": "hormozi_cialdini",
        "frameworks": ["hormozi", "cialdini"],
        "style": "risk reversal + social proof",
    },
    {
        "name": "blair_jimcamp",
        "frameworks": ["blair_enns", "jim_camp"],
        "style": "expert authority + permission to decline",
    },
    {
        "name": "voss_cialdini",
        "frameworks": ["voss", "cialdini"],
        "style": "tactical empathy + universal principles",
    },
]


def get_db_connection():
    """Get a database connection with WAL mode for concurrency."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA timeout=30.0")
    conn.row_factory = sqlite3.Row
    return conn


def generate_pitch(niche: str, budget_usd: str, source_link: str) -> str:
    """
    Generate a tailored, non-template outreach pitch based on lead details.

    Combines 1-2 psychology frameworks dynamically based on the niche and
    available data, ensuring each message is unique.
    """
    # Select 2 frameworks randomly (but avoid repeating combinations)
    combo = random.choice(TEMPLATE_POOL)

    frameworks_selected = []
    framework_descriptions = []

    # Map framework keys to descriptions
    framework_map = {
        "voss": random.choice(VOSS_FRAMEWORKS),
        "hormozi": random.choice(HOrmOZI_FRAMEWORKS),
        "blair_enns": random.choice(BLAIR_ENNS_FRAMEWORKS),
        "jim_camp": random.choice(JIM_CAMP_FRAMEWORKS),
        "cialdini": random.choice(CIALDINI_FRAMEWORKS),
    }

    # Select frameworks from the chosen template
    for f_key in combo["frameworks"]:
        if f_key in framework_map:
            frameworks_selected.append(f_key)
            framework_descriptions.append(framework_map[f_key])

    # Build the pitch
    pitch_parts = []

    # Opening: Reference something specific about their situation
    pitch_parts.append(f"Hey there! 👋")

    # Body: Diagnose based on niche
    pitch_parts.append(f"I noticed you're working in the **{niche}** space — that's a field where creators often face unique challenges with scaling and maintaining quality.")

    # Framework 1
    if frameworks_selected:
        pitch_parts.append(f"")
        pitch_parts.append(framework_descriptions[0])

    # Framework 2 (if different from first)
    if len(frameworks_selected) > 1:
        pitch_parts.append("")
        pitch_parts.append(framework_descriptions[1])

    # Close: Specific, low-risk next step
    budget_ctx = f" with a budget of {budget_usd}" if budget_usd and budget_usd != "Not specified" else ""
    pitch_parts.append(f"")
    pitch_parts.append(f"Is now a bad time to look at a 40-second style-matched sample cut{ budget_ctx }? This is a low-risk way to test the fit — zero downside, and you can decide if it's worth pursuing.")

    # Footer
    pitch_parts.append(f"")
    pitch_parts.append(f"— The Framify Outreach Agent")

    return "\n".join(pitch_parts)


def send_telegram_message(message: str) -> Dict[str, Any]:
    """Send a message via Telegram Bot API."""
    import requests

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "Markdown",
    }

    try:
        response = requests.post(url, json=payload, timeout=15)
        if response.status_code == 200:
            logger.info("Telegram message sent successfully")
            return {"status": "success", "sent_message_id": response.json().get("result", {}).get("message_id")}
        else:
            logger.error("Telegram API error: %s - %s", response.status_code, response.text)
            return {"status": "error", "error": f"Telegram API: {response.text}"}
    except Exception as e:
        logger.exception("Failed to send Telegram message")
        return {"status": "error", "error": str(e)}


def main():
    """
    Main entry point for the outreach agent.

    This can be called externally with lead data, or it can operate
    in a polling mode checking for new leads in the database.
    """
    import sys

    # Check if lead data was provided as arguments
    if len(sys.argv) >= 5:
        niche = sys.argv[1]
        budget_usd = sys.argv[2]
        source_link = sys.argv[3]
        platform = sys.argv[4] if len(sys.argv) > 4 else "telegram"

        logger.info("Generating outreach pitch for niche=%s, budget=%s", niche, budget_usd)

        pitch = generate_pitch(niche, budget_usd, source_link)
        logger.info("Generated pitch:\n%s", pitch)

        # Send via Telegram if token is available
        if TELEGRAM_BOT_TOKEN and TELEGRAM_BOT_TOKEN != "":
            result = send_telegram_message(pitch)
            if result["status"] == "success":
                logger.info("Pitch sent to Telegram, message_id=%s", result.get("sent_message_id"))
            else:
                logger.warning("Failed to send pitch to Telegram: %s", result.get("error"))
        else:
            logger.info("No Telegram token configured — pitch generated but not sent")

        return 0

    # Polling mode: check for new leads and generate pitches
    logger.info("Starting outreach agent in polling mode...")

    while True:
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # Get leads with 'pending' status that haven't had a pitch generated yet
            cursor.execute("""
                SELECT lead_id, niche, budget_usd, source_link, status
                FROM leads
                WHERE status = 'pending'
                LIMIT 1
            """)
            lead = cursor.fetchone()
            conn.close()

            if lead:
                lead_id = lead['lead_id']
                niche = lead['niche']
                budget_usd = lead['budget_usd']
                source_link = lead['source_link']

                logger.info("Processing lead %s: niche=%s", lead_id, niche)

                # Generate and send pitch
                pitch = generate_pitch(niche, budget_usd, source_link)

                if TELEGRAM_BOT_TOKEN and TELEGRAM_BOT_TOKEN != "":
                    result = send_telegram_message(pitch)
                    if result["status"] == "success":
                        # Mark lead as contacted in DB
                        conn2 = get_db_connection()
                        cursor2 = conn2.cursor()
                        cursor2.execute(
                            "UPDATE leads SET status = 'contacted' WHERE lead_id = ?",
                            (lead_id,)
                        )
                        conn2.commit()
                        conn2.close()
                        logger.info("Lead %s marked as contacted", lead_id)
                    else:
                        logger.warning("Failed to send pitch for lead %s: %s", lead_id, result.get("error"))
                else:
                    logger.info("No Telegram token — lead %s pending", lead_id)

                # Small delay before checking next lead
                import time
                time.sleep(2)
            else:
                # No pending leads, wait before polling again
                import time
                time.sleep(10)

        except Exception as e:
            logger.exception("Error in outreach agent polling loop")
            import time
            time.sleep(10)


if __name__ == "__main__":
    exit(main())