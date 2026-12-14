#!/usr/bin/env python3
"""
Database connection pool and utilities for framify-agent.

Provides thread-safe SQLite connection pooling with WAL mode,
busy timeout, and connection reuse for concurrent access
from Flask app, n8n webhooks, and background agents.
"""

import sqlite3
import threading
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Optional, Iterator

logger = logging.getLogger("framify-db")

# ──────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent
DB_PATH = BASE_DIR / "reward_ledger.db"
POOL_SIZE = 5  # Number of connections to maintain in pool
BUSY_TIMEOUT_MS = 30000  # 30 seconds


# ──────────────────────────────────────────────────────────────
# Connection Pool
# ──────────────────────────────────────────────────────────────
class ConnectionPool:
    """Thread-safe SQLite connection pool with WAL mode."""

    def __init__(self, db_path: Path, pool_size: int = POOL_SIZE):
        self.db_path = str(db_path)
        self.pool_size = pool_size
        self._pool: list[sqlite3.Connection] = []
        self._lock = threading.Lock()
        self._initialized = False
        self._init_lock = threading.Lock()

    def _create_connection(self) -> sqlite3.Connection:
        """Create a new connection with optimal settings for concurrency."""
        conn = sqlite3.connect(
            self.db_path,
            check_same_thread=False,  # Allow use across threads
            timeout=BUSY_TIMEOUT_MS / 1000.0,
        )
        # Configure for concurrent access
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA mmap_size=268435456")  # 256MB mmap
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_initialized(self):
        """Lazy initialization of the pool and database schema."""
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            # Create initial connections
            for _ in range(self.pool_size):
                self._pool.append(self._create_connection())
            self._init_schema()
            self._initialized = True
            logger.info("Database pool initialized with %d connections at %s", self.pool_size, self.db_path)

    def _init_schema(self):
        """Initialize database schema using a pooled connection."""
        conn = self._pool[0]
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                lead_id TEXT PRIMARY KEY,
                niche TEXT,
                budget_usd TEXT,
                source_link TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

    @contextmanager
    def get_connection(self) -> Iterator[sqlite3.Connection]:
        """Get a connection from the pool (blocking if pool exhausted)."""
        self._ensure_initialized()
        conn = None
        with self._lock:
            if self._pool:
                conn = self._pool.pop()
            else:
                # Pool exhausted - create overflow connection
                conn = self._create_connection()
                logger.debug("Pool exhausted, created overflow connection")

        try:
            yield conn
        finally:
            # Return connection to pool
            with self._lock:
                if len(self._pool) < self.pool_size:
                    self._pool.append(conn)
                else:
                    # Pool full - close overflow connection
                    conn.close()

    def close_all(self):
        """Close all pooled connections."""
        with self._lock:
            for conn in self._pool:
                conn.close()
            self._pool.clear()
        self._initialized = False
        logger.info("Database pool closed")


# ──────────────────────────────────────────────────────────────
# Global pool instance
# ──────────────────────────────────────────────────────────────
_pool: Optional[ConnectionPool] = None
_pool_lock = threading.Lock()


def get_pool() -> ConnectionPool:
    """Get the global connection pool (singleton)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ConnectionPool(DB_PATH)
        return _pool


@contextmanager
def get_db_connection() -> Iterator[sqlite3.Connection]:
    """
    Context manager for database connections.

    Usage:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM leads")
            rows = cursor.fetchall()
    """
    pool = get_pool()
    with pool.get_connection() as conn:
        yield conn


def init_db():
    """Initialize database schema (called at startup)."""
    pool = get_pool()
    # Just accessing pool ensures initialization
    with pool.get_connection():
        pass
    logger.info("Database initialized at %s", DB_PATH)


# ──────────────────────────────────────────────────────────────
# Convenience functions for common operations
# ──────────────────────────────────────────────────────────────

def execute_query(query: str, params: tuple = ()) -> list[sqlite3.Row]:
    """Execute a SELECT query and return all rows."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.fetchall()


def execute_one(query: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    """Execute a SELECT query and return one row."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.fetchone()


def execute_write(query: str, params: tuple = ()) -> int:
    """Execute an INSERT/UPDATE/DELETE and return affected row count."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return cursor.rowcount


def execute_insert(query: str, params: tuple = ()) -> str:
    """Execute an INSERT and return the lastrowid (as string for lead_id)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return str(cursor.lastrowid)


def close_pool():
    """Close the global connection pool (for graceful shutdown)."""
    global _pool
    with _pool_lock:
        if _pool:
            _pool.close_all()
            _pool = None