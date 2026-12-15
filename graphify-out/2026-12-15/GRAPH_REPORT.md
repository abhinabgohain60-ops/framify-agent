# Graph Report - framify-agent  (2026-12-15)

## Corpus Check
- 33 files · ~21,984 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 1 file(s) not represented in the graph (top: (none) 1)

## Summary
- 378 nodes · 589 edges · 19 communities (9 shown, 10 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS · INFERRED: 1 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `955c5b7a`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- gig_scout.py
- main.py
- Team 2 Worker Alpha Outreach
- Team 2 Worker Beta Outreach
- keep-alive
- T1WorkerAlpha
- T1WorkerBeta
- T2Manager
- Team 2 Outreach Manager
- ConnectionPool
- force
- RewardLedger
- main.py
- main.py
- filter_budget
- _env
- _groq_call
- _is_valid_post_body

## God Nodes (most connected - your core abstractions)
1. `T2WorkerAlpha` - 21 edges
2. `T2WorkerBeta` - 20 edges
3. `T1WorkerAlpha` - 17 edges
4. `T1WorkerBeta` - 17 edges
5. `run_scout_once()` - 16 edges
6. `T2Manager` - 12 edges
7. `T1Manager` - 12 edges
8. `get_db_connection()` - 11 edges
9. `ConnectionPool` - 9 edges
10. `_env()` - 8 edges

## Surprising Connections (you probably didn't know these)
- `health_check()` --calls--> `get_db_connection()`  [EXTRACTED]
  main.py → utils/db.py
- `main()` --calls--> `execute_query()`  [EXTRACTED]
  x_agents/outreach_drafter.py → utils/db.py
- `main()` --calls--> `execute_write()`  [EXTRACTED]
  x_agents/outreach_drafter.py → utils/db.py
- `scout()` --calls--> `send_telegram()`  [EXTRACTED]
  main.py → gig_scout.py
- `scout()` --calls--> `run_scout_once()`  [EXTRACTED]
  main.py → gig_scout.py

## Import Cycles
- None detected.

## Communities (19 total, 10 thin omitted)

### Community 0 - "gig_scout.py"
Cohesion: 0.17
Nodes (7): _fetch_arctic_shift(), fetch_posts(), filter_recent(), _http_get(), _parse_dt(), _parse_rss(), _post_time()

### Community 1 - "main.py"
Cohesion: 0.09
Nodes (9): generate_pitch(), EvolutionEngine, init(), init(), init(), init(), init(), init() (+1 more)

### Community 4 - "keep-alive"
Cohesion: 0.08
Nodes (27): GROQ_API_KEY, REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, jobs, keep-alive, scout-30min (+19 more)

### Community 11 - "force"
Cohesion: 0.15
Nodes (13): default, description, required, force, trigger_type, on, schedule, workflow_dispatch (+5 more)

### Community 13 - "main.py"
Cohesion: 0.10
Nodes (10): close_pool(), execute_insert(), execute_one(), execute_query(), execute_write(), get_db_connection(), get_pool(), init_db() (+2 more)

### Community 14 - "main.py"
Cohesion: 0.09
Nodes (12): _has_client_intent(), _has_for_hire_in_title(), _has_rejection_signal(), _has_service_keyword(), run_scout_once(), send_telegram(), start_background_loop(), loop() (+4 more)

### Community 15 - "filter_budget"
Cohesion: 0.18
Nodes (6): _extract_budget(), _extract_budget_tiered(), filter_budget(), _has_good_budget_signal(), _has_low_budget_signal(), _is_shortform_post()

### Community 16 - "_env"
Cohesion: 0.43
Nodes (8): _env(), _is_seen(), _is_seen_supabase(), _mark_seen(), _mark_seen_supabase(), _save_seen(), _supabase_available(), _supabase_headers()

### Community 17 - "_groq_call"
Cohesion: 0.29
Nodes (4): _groq_call(), _groq_pace(), groq_qualify(), _strip_json_fences()

## Knowledge Gaps
- **10 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `T2WorkerAlpha` connect `Team 2 Worker Alpha Outreach` to `main.py`?**
  _High betweenness centrality (0.159) - this node is a cross-community bridge._
- **Should `main.py` be split into smaller, more focused modules?**
  _Cohesion score 0.09090909090909091 - nodes in this community are weakly interconnected._
- **Why does `T2WorkerBeta` connect `Team 2 Worker Beta Outreach` to `main.py`?**
  _High betweenness centrality (0.151) - this node is a cross-community bridge._
- **Should `Team 2 Worker Alpha Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.07657657657657657 - nodes in this community are weakly interconnected._
- **Why does `T1WorkerBeta` connect `T1WorkerBeta` to `main.py`?**
  _High betweenness centrality (0.125) - this node is a cross-community bridge._
- **Should `Team 2 Worker Beta Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.08067226890756303 - nodes in this community are weakly interconnected._
- **Should `keep-alive` be split into smaller, more focused modules?**
  _Cohesion score 0.07671957671957672 - nodes in this community are weakly interconnected._