#!/usr/bin/env python3
"""
Framify Agent — Autonomous X Client Acquisition System
Flask entry point with 4 endpoints:
- GET  /x-scout      — Trigger Team 1 search (dry_run supported)
- POST /x-replies    — Webhook for X reply processing
- GET  /x-evolve     — Trigger daily evolution loop
- GET  /x-health     — Health check + system status
"""

import os
import json
import sqlite3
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
AGENTS_DIR = BASE_DIR / "x_agents" / "agents"
DB_PATH = BASE_DIR / "reward_ledger.db"
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8513926902")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# X API Credentials (from Render env vars)
X_BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")
X_API_KEY = os.getenv("X_API_KEY")
X_API_SECRET = os.getenv("X_API_SECRET")
X_ACCESS_TOKEN = os.getenv("X_ACCESS_TOKEN")
X_ACCESS_SECRET = os.getenv("X_ACCESS_SECRET")

# ============================================================
# DATABASE INITIALIZATION
# ============================================================
def init_db():
    """Initialize SQLite database with all required tables."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Agent registry
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            team TEXT NOT NULL,
            role TEXT NOT NULL,
            nickname TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            active INTEGER DEFAULT 1
        )
    """)

    # Reward ledger
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reward_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            action TEXT NOT NULL,
            score_delta INTEGER NOT NULL,
            metadata TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
        )
    """)

    # DM history for deduplication
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dm_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            handle TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            approach TEXT,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(handle, agent_id)
        )
    """)

    # Lead tracking
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            lead_id TEXT PRIMARY KEY,
            source_worker TEXT,
            tier TEXT,
            budget_signal TEXT,
            need_summary TEXT,
            urgency TEXT,
            contact_handle TEXT,
            recommended_approach TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Circuit breaker state
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS circuit_breaker (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            triggered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            error_code INTEGER,
            handle TEXT,
            resolved_at TIMESTAMP,
            active INTEGER DEFAULT 1
        )
    """)

    # Register all 6 agents
    agents = [
        ("t1_worker_alpha", "team_1", "niche_creator_hunter", "Creator Hunter Alpha"),
        ("t1_worker_beta", "team_1", "agency_launch_hunter", "Launch Hunter Beta"),
        ("t1_manager", "team_1", "lead_allocator", "Lead Architect"),
        ("t2_worker_alpha", "team_2", "psychology_outreach", "Mind Architect Alpha"),
        ("t2_worker_beta", "team_2", "authority_proof_outreach", "Credibility Architect Beta"),
        ("t2_manager", "team_2", "outreach_orchestrator", "Outreach Commander"),
    ]

    for agent_id, team, role, nickname in agents:
        cursor.execute("""
            INSERT OR IGNORE INTO agents (agent_id, team, role, nickname)
            VALUES (?, ?, ?, ?)
        """, (agent_id, team, role, nickname))

    conn.commit()
    conn.close()

    # Initialize supervisor ledger & evolution engine
    from x_agents import supervisor
    supervisor.init(str(AGENTS_DIR))

    logger.info("Database initialized at %s", DB_PATH)


def get_db_connection():
    """Get a database connection with row factory."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ============================================================
# HELPER FUNCTIONS
# ============================================================
def log_reward(agent_id: str, action: str, score_delta: int, metadata: Optional[Dict] = None):
    """Log a reward/penalty event to the ledger."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO reward_ledger (agent_id, action, score_delta, metadata)
        VALUES (?, ?, ?, ?)
    """, (agent_id, action, score_delta, json.dumps(metadata) if metadata else None))
    conn.commit()
    conn.close()


def get_agent_score(agent_id: str, hours: int = 72) -> int:
    """Get rolling score for an agent over the last N hours."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COALESCE(SUM(score_delta), 0) as total
        FROM reward_ledger
        WHERE agent_id = ?
        AND timestamp >= datetime('now', ?)
    """, (agent_id, f'-{hours} hours'))
    row = cursor.fetchone()
    conn.close()
    return row['total'] if row else 0


def send_telegram_alert(message: str):
    """Send alert to Telegram chat."""
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN not set, skipping alert")
        return
    try:
        import requests
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": message, "parse_mode": "HTML"}
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        logger.error("Telegram alert failed: %s", e)


def check_circuit_breaker() -> bool:
    """Check if circuit breaker is active."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 1 FROM circuit_breaker
        WHERE active = 1
        AND triggered_at >= datetime('now', '-6 hours')
        LIMIT 1
    """)
    row = cursor.fetchone()
    conn.close()
    return row is not None


def trigger_circuit_breaker(error_code: int, handle: str):
    """Activate circuit breaker for 6 hours."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO circuit_breaker (error_code, handle, active)
        VALUES (?, ?, 1)
    """, (error_code, handle))
    conn.commit()
    conn.close()
    send_telegram_alert(f"⚠️ Circuit breaker triggered: HTTP {error_code} on @{handle}. Paused 6h.")


# ============================================================
# AGENT IMPORTS (lazy-loaded to avoid circular imports)
# ============================================================
def get_t1_worker_alpha():
    from x_agents.t1_worker_alpha import T1WorkerAlpha
    return T1WorkerAlpha("t1_worker_alpha", {}, {})


def get_t1_worker_beta():
    from x_agents.t1_worker_beta import T1WorkerBeta
    return T1WorkerBeta("t1_worker_beta", {}, {})


def get_t1_manager():
    from x_agents.t1_manager import T1Manager
    return T1Manager()


def get_t2_manager():
    from x_agents.t2_manager import T2Manager
    return T2Manager()


def get_t2_worker_alpha():
    from x_agents.t2_worker_alpha import T2WorkerAlpha
    return T2WorkerAlpha()


def get_t2_worker_beta():
    from x_agents.t2_worker_beta import T2WorkerBeta
    return T2WorkerBeta()


# ============================================================
# ENDPOINT: /x-health
# ============================================================
@app.route("/x-health", methods=["GET"])
def health_check():
    """Health check endpoint — returns system status."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Agent statuses
    cursor.execute("SELECT agent_id, team, role, active FROM agents")
    agents = [dict(row) for row in cursor.fetchall()]

    # Recent reward totals (72h)
    cursor.execute("""
        SELECT agent_id, COALESCE(SUM(score_delta), 0) as score_72h
        FROM reward_ledger
        WHERE timestamp >= datetime('now', '-72 hours')
        GROUP BY agent_id
    """)
    scores = {row['agent_id']: row['score_72h'] for row in cursor.fetchall()}

    # DMs sent today
    cursor.execute("""
        SELECT COUNT(*) as count FROM dm_history
        WHERE date(sent_at) = date('now')
    """)
    dms_today = cursor.fetchone()['count']

    # Circuit breaker status
    cb_active = check_circuit_breaker()

    conn.close()

    # Add scores to agents
    for agent in agents:
        agent['score_72h'] = scores.get(agent['agent_id'], 0)

    return jsonify({
        "status": "healthy" if not cb_active else "circuit_breaker_active",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "circuit_breaker_active": cb_active,
        "dms_sent_today": dms_today,
        "daily_dm_limit": 12,
        "agents": agents,
        "env_check": {
            "X_BEARER_TOKEN": bool(X_BEARER_TOKEN),
            "X_API_KEY": bool(X_API_KEY),
            "X_API_SECRET": bool(X_API_SECRET),
            "X_ACCESS_TOKEN": bool(X_ACCESS_TOKEN),
            "X_ACCESS_SECRET": bool(X_ACCESS_SECRET),
            "TELEGRAM_BOT_TOKEN": bool(TELEGRAM_BOT_TOKEN),
            "TELEGRAM_CHAT_ID": TELEGRAM_CHAT_ID
        }
    })


# ============================================================
# ENDPOINT: /x-scout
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
        # Run both T1 workers
        alpha = get_t1_worker_alpha()
        beta = get_t1_worker_beta()

        alpha_results = alpha.run_search_cycle(dry_run=dry_run)
        beta_results = beta.run_search_cycle(dry_run=dry_run)

        all_leads = alpha_results.get("qualified_leads", []) + beta_results.get("qualified_leads", [])

        # Run T1 Manager to tier and allocate
        manager = get_t1_manager()
        allocation = manager.allocate_leads(all_leads, dry_run=dry_run)

        # Log rewards
        log_reward("t1_worker_alpha", "search_cycle_complete", 0, {"leads_found": len(alpha_results.get("qualified_leads", []))})
        log_reward("t1_worker_beta", "search_cycle_complete", 0, {"leads_found": len(beta_results.get("qualified_leads", []))})
        log_reward("t1_manager", "allocation_complete", 0, {"leads_allocated": allocation.get("total_allocated", 0)})

        return jsonify({
            "status": "success",
            "dry_run": dry_run,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "t1_alpha": {
                "queries_run": alpha_results.get("queries_run", 0),
                "leads_found": alpha_results.get("leads_found", 0),
                "qualified": len(alpha_results.get("qualified_leads", []))
            },
            "t1_beta": {
                "queries_run": beta_results.get("queries_run", 0),
                "leads_found": beta_results.get("leads_found", 0),
                "qualified": len(beta_results.get("qualified_leads", []))
            },
            "total_qualified_leads": len(all_leads),
            "allocation": allocation
        })

    except Exception as e:
        logger.exception("Scout cycle failed")
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }), 500


# ============================================================
# ENDPOINT: /x-replies
# ============================================================
@app.route("/x-replies", methods=["POST"])
def process_replies():
    """
    Webhook endpoint for processing X replies.
    Expected JSON:
    {
        "handle": "@username",
        "reply_text": "reply content",
        "lead_id": "uuid",
        "conversation_id": "optional"
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"status": "error", "error": "No JSON body"}), 400

        handle = data.get("handle")
        reply_text = data.get("reply_text")
        lead_id = data.get("lead_id")

        if not all([handle, reply_text, lead_id]):
            return jsonify({"status": "error", "error": "Missing required fields"}), 400

        logger.info("Processing reply from %s for lead %s", handle, lead_id)

        # Run T2 Manager reply processing
        manager = get_t2_manager()
        result = manager.process_reply(handle, reply_text, lead_id)

        # Log reward for T2 Manager
        log_reward("t2_manager", "reply_processed", 1, {"handle": handle, "lead_id": lead_id})

        return jsonify({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "willing_detected": result.get("willing", False),
            "confidence": result.get("confidence", 0),
            "action": result.get("action", "none")
        })

    except Exception as e:
        logger.exception("Reply processing failed")
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }), 500


# ============================================================
# ENDPOINT: /x-evolve
# ============================================================
@app.route("/x-evolve", methods=["GET"])
def evolve():
    """
    Trigger daily evolution loop for all agents.
    Runs:
    - 72-hour survival check for all workers
    - Daily performance review
    - Prompt mutation for underperformers
    """
    logger.info("Starting daily evolution cycle")

    try:
        results = {}

        # T1 Workers evolution
        for worker_id in ["t1_worker_alpha", "t1_worker_beta"]:
            if worker_id == "t1_worker_alpha":
                worker = get_t1_worker_alpha()
            else:
                worker = get_t1_worker_beta()

            evolution_result = worker.daily_evolution_check()
            results[worker_id] = evolution_result

            # Check 72-hour survival
            score_72h = get_agent_score(worker_id, 72)
            sibling_id = "t1_worker_beta" if worker_id == "t1_worker_alpha" else "t1_worker_alpha"
            sibling_score = get_agent_score(sibling_id, 72)

            if score_72h < 10 and sibling_score > score_72h:  # < 1 qualified client approx
                clone_result = worker.clone_from_sibling(sibling_id)
                results[worker_id]["cloned"] = clone_result
                log_reward(worker_id, "cloned_from_sibling", -50, {"sibling": sibling_id})
                send_telegram_alert(f"🧬 EVOLUTION: {worker_id} archived & cloned from {sibling_id} (72h score: {score_72h} vs {sibling_score})")

        # T1 Manager evolution
        manager1 = get_t1_manager()
        results["t1_manager"] = manager1.daily_budget_review()

        # T2 Workers evolution
        for worker_id in ["t2_worker_alpha", "t2_worker_beta"]:
            if worker_id == "t2_worker_alpha":
                worker = get_t2_worker_alpha()
            else:
                worker = get_t2_worker_beta()

            evolution_result = worker.daily_evolution_check()
            results[worker_id] = evolution_result

            # Check 72-hour survival
            score_72h = get_agent_score(worker_id, 72)
            sibling_id = "t2_worker_beta" if worker_id == "t2_worker_alpha" else "t2_worker_alpha"
            sibling_score = get_agent_score(sibling_id, 72)

            if score_72h < 10 and sibling_score > score_72h:
                clone_result = worker.clone_from_sibling(sibling_id)
                results[worker_id]["cloned"] = clone_result
                log_reward(worker_id, "cloned_from_sibling", -50, {"sibling": sibling_id})
                send_telegram_alert(f"🧬 EVOLUTION: {worker_id} archived & cloned from {sibling_id} (72h score: {score_72h} vs {sibling_score})")

        # T2 Manager evolution
        manager2 = get_t2_manager()
        results["t2_manager"] = manager2.daily_cadence_audit()

        # Log evolution cycle
        for agent_id, result in results.items():
            log_reward(agent_id, "evolution_cycle", 0, result)

        return jsonify({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "results": results
        })

    except Exception as e:
        logger.exception("Evolution cycle failed")
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }), 500


# ============================================================
# STARTUP
# ============================================================
if __name__ == "__main__":
    init_db()
    port = int(os.getenv("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)