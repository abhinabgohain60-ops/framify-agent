#!/usr/bin/env python3
"""
Framify Agent — Manual Approval Outreach System
Flask entry point with minimal endpoints:
- GET  /x-health     — Health check + system status
- GET  /x-scout      — Trigger lead scout (dry_run supported)
- GET  /telegram-reaction — Telegram message_reaction handler
"""

import os
import sys
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional
from flask import Flask, request, jsonify

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("framify-agent")

app = Flask(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
BASE_DIR = Path(__file__).parent
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8513926902")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Telegram reaction webhook
TELEGRAM_REACTION_URL = os.getenv("TELEGRAM_REACTION_URL", "https://framify-agent.onrender.com/telegram-reaction")

# ============================================================
# DATABASE — Use connection pool for thread safety
# ============================================================
from utils.db import init_db, get_db_connection, close_pool


# ============================================================
# TELEGRAM REACTION HANDLER
# ============================================================
@app.route("/telegram-reaction", methods=["POST"])
def telegram_reaction():
    """
    Handle Telegram message_reaction updates.
    Listens for emoji reactions (👍, 🔥, etc.) on lead posts in chat 8513926902.
    When a reaction is detected, the single Outreach Agent generates a tailored pitch.
    """
    try:
        update = request.get_json()
        if not update:
            return jsonify({"status": "error", "error": "No JSON body"}), 400

        # Check if this is a message_reaction update
        reaction = update.get("message_reaction", {})
        if not reaction:
            return jsonify({"status": "ignored", "error": "Not a message_reaction"}), 200

        emoji = reaction.get("emoji", {}).get("text", "")
        message_id = reaction.get("message_id", {}).get("message_id", "")

        if not emoji:
            return jsonify({"status": "ignored", "error": "No emoji detected"}), 200

        logger.info("Telegram reaction detected: %s on message %s", emoji, message_id)

        # Trigger the Outreach Agent to generate a tailored pitch
        # The agent will check the DB for pending leads and generate a pitch
        import subprocess
        try:
            subprocess.Popen([
                sys.executable,
                str(BASE_DIR / "x_agents" / "outreach_drafter.py")
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info("Outreach Agent triggered by Telegram reaction %s", emoji)
        except Exception as e:
            logger.debug("Could not launch outreach agent: %s", e)

        # Extract lead text from the replied message for logging
        # The reaction is on a lead card message; we acknowledge and let the agent handle pitch generation

        return jsonify({
            "status": "received",
            "emoji": emoji,
            "message_id": message_id,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

    except Exception as e:
        logger.exception("Telegram reaction handler failed")
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }), 500


# ============================================================
# HEALTH CHECK ENDPOINT
# ============================================================
@app.route("/x-health", methods=["GET"])
def health_check():
    """Health check endpoint — returns system status."""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as count FROM leads")
            lead_count = cursor.fetchone()['count']

        return jsonify({
            "status": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "circuit_breaker_active": False,
            "leads_in_system": lead_count,
            "endpoints": {
                "x_health": "/x-health",
                "x_scout": "/x-scout",
                "telegram_reaction": "/telegram-reaction"
            }
        })
    except Exception as e:
        logger.exception("Health check database error")
        return jsonify({
            "status": "degraded",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "error": f"Database error: {str(e)}",
            "endpoints": {
                "x_health": "/x-health",
                "x_scout": "/x-scout",
                "telegram_reaction": "/telegram-reaction"
            }
        }), 500


# ============================================================
# SCOUT ENDPOINT
# ============================================================
@app.route("/x-scout", methods=["GET"])
def scout():
    """
    Trigger Team 1 search cycle.
    Query params:
    - dry_run=true: Run search but don't save leads or send to Team 2
    """
    dry_run = request.args.get("dry_run", "false").lower() == "true"

    logger.info("Starting scout cycle (dry_run=%s)", dry_run)

    try:
        from gig_scout import run_scout_once
        result = run_scout_once(test=dry_run)

        # If not test mode, send leads to Telegram as clean cards (no drafted DM)
        if not dry_run:
            from gig_scout import send_telegram
            # Send clean lead cards without "Drafted outreach DM:" prefix
            for key, post in result.get("unique_posts", []):
                title = post.get("title", "")
                link = post.get("link", "")
                budget = post.get("budget_usd", "Not specified")
                niche = post.get("niche", "Not specified")

                # Build clean card WITHOUT drafted DM
                msg = (
                    f"🎯 Framify Qualified Lead\n\n"
                    f"Budget (USD): {budget}\n"
                    f"Niche: {niche}\n"
                    f"Source: {link}\n\n"
                    f"React with 👍 or 🔥 to have the Outreach Agent generate a tailored pitch."
                )

                send_telegram(msg)

        # Always import and potentially run the outreach agent for non-dry-run mode
        if not dry_run:
            # Optionally trigger the outreach agent to process recent leads
            # This runs in background; the agent checks the DB for pending leads
            import subprocess
            try:
                # Pass first lead's data if available, otherwise empty strings
                first_lead = result.get("unique_posts", [None])[0]
                if first_lead:
                    first_niche = first_lead[1].get("niche", "") if len(first_lead) > 1 else ""
                    first_budget = first_lead[1].get("budget_usd", "") if len(first_lead) > 1 else ""
                    first_link = first_lead[1].get("link", "") if len(first_lead) > 1 else ""
                else:
                    first_niche = first_budget = first_link = ""
                subprocess.Popen([
                    sys.executable, str(BASE_DIR / "x_agents" / "outreach_drafter.py"),
                    first_niche, first_budget, first_link, "telegram"
                ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:
                logger.debug("Could not launch outreach agent subprocess: %s", e)

        return jsonify({
            "status": "success",
            "dry_run": dry_run,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_qualified_leads": result.get("qualified", 0),
            "telegram_sent": result.get("sent", 0)
        })

    except Exception as e:
        logger.exception("Scout cycle failed")
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }), 500


# ============================================================
# GRACEFUL SHUTDOWN
# ============================================================
@app.teardown_appcontext
def teardown_db(exception):
    """Close database connections on app context teardown."""
    pass  # Pool handles connection lifecycle

import atexit
atexit.register(close_pool)


# ============================================================
# ENTRY POINT
# ============================================================
if __name__ == "__main__":
    # Render requires binding to 0.0.0.0 on the PORT env var
    port = int(os.environ.get("PORT", 10000))
    logger.info("Starting Framify Agent on port %d", port)
    app.run(host="0.0.0.0", port=port, debug=False)