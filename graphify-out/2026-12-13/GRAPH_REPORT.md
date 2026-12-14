# Graph Report - framify-agent  (2026-12-13)

## Corpus Check
- 32 files · ~21,061 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 1 file(s) not represented in the graph (top: (none) 1)

## Summary
- 339 nodes · 523 edges · 14 communities (5 shown, 9 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS · INFERRED: 1 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `c5f501cb`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Reddit Gig Scout Scraper
- main.py
- Team 2 Worker Alpha Outreach
- Team 2 Worker Beta Outreach
- keep-alive
- T1WorkerAlpha
- T1WorkerBeta
- T2Manager
- Team 2 Outreach Manager
- force
- RewardLedger
- get_db_connection

## God Nodes (most connected - your core abstractions)
1. `T2WorkerAlpha` - 21 edges
2. `T2WorkerBeta` - 20 edges
3. `T1WorkerAlpha` - 17 edges
4. `T1WorkerBeta` - 17 edges
5. `run_scout_once()` - 13 edges
6. `T2Manager` - 12 edges
7. `T1Manager` - 12 edges
8. `_env()` - 8 edges
9. `RewardLedger` - 8 edges
10. `filter_budget()` - 7 edges

## Surprising Connections (you probably didn't know these)
- `scout()` --calls--> `send_telegram()`  [EXTRACTED]
  main.py → gig_scout.py
- `scout()` --calls--> `run_scout_once()`  [EXTRACTED]
  main.py → gig_scout.py

## Import Cycles
- None detected.

## Communities (14 total, 9 thin omitted)

### Community 0 - "Reddit Gig Scout Scraper"
Cohesion: 0.06
Nodes (33): _env(), _extract_budget(), _extract_budget_tiered(), _fetch_arctic_shift(), fetch_posts(), filter_budget(), filter_recent(), _groq_call() (+25 more)

### Community 1 - "main.py"
Cohesion: 0.08
Nodes (13): init_db(), generate_pitch(), get_db_connection(), main(), send_telegram_message(), EvolutionEngine, init(), init() (+5 more)

### Community 4 - "keep-alive"
Cohesion: 0.08
Nodes (27): GROQ_API_KEY, REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, jobs, keep-alive, scout-30min (+19 more)

### Community 11 - "force"
Cohesion: 0.15
Nodes (13): default, description, required, force, trigger_type, on, schedule, workflow_dispatch (+5 more)

### Community 13 - "get_db_connection"
Cohesion: 0.29
Nodes (3): get_db_connection(), health_check(), telegram_reaction()

## Knowledge Gaps
- **9 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `T2WorkerAlpha` connect `Team 2 Worker Alpha Outreach` to `main.py`?**
  _High betweenness centrality (0.174) - this node is a cross-community bridge._
- **Should `Reddit Gig Scout Scraper` be split into smaller, more focused modules?**
  _Cohesion score 0.06298701298701298 - nodes in this community are weakly interconnected._
- **Why does `T2WorkerBeta` connect `Team 2 Worker Beta Outreach` to `main.py`?**
  _High betweenness centrality (0.165) - this node is a cross-community bridge._
- **Should `main.py` be split into smaller, more focused modules?**
  _Cohesion score 0.08220211161387632 - nodes in this community are weakly interconnected._
- **Why does `T1WorkerAlpha` connect `T1WorkerAlpha` to `main.py`?**
  _High betweenness centrality (0.137) - this node is a cross-community bridge._
- **Should `Team 2 Worker Alpha Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.07657657657657657 - nodes in this community are weakly interconnected._
- **Should `Team 2 Worker Beta Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.08067226890756303 - nodes in this community are weakly interconnected._