# Graph Report - framify-agent  (2026-12-12)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 311 nodes · 503 edges · 11 communities (4 shown, 7 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS · INFERRED: 1 edges (avg confidence: 0.85)
- Token cost: 15,843 input · 103 output

## Graph Freshness
- Built from commit: `97000609`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Reddit Gig Scout Scraper
- Database and Reward Ledger
- Team 2 Worker Alpha Outreach
- Team 2 Worker Beta Outreach
- Flask API Server Routing
- Team 1 Worker Alpha Search
- Team 1 Worker Beta Search
- GitHub Actions Automation Workflow
- Team 2 Outreach Manager
- Team 1 Strategy Manager
- Agent Reward Ledger System

## God Nodes (most connected - your core abstractions)
1. `T2WorkerAlpha` - 23 edges
2. `T2WorkerBeta` - 22 edges
3. `T1WorkerAlpha` - 17 edges
4. `T1WorkerBeta` - 17 edges
5. `T2Manager` - 14 edges
6. `T1Manager` - 12 edges
7. `run_scout_once()` - 12 edges
8. `evolve()` - 12 edges
9. `_env()` - 8 edges
10. `get_db_connection()` - 8 edges

## Surprising Connections (you probably didn't know these)
- `get_t2_worker_alpha()` --calls--> `T2WorkerAlpha`  [EXTRACTED]
  main.py → x_agents/t2_worker_alpha.py
- `get_t2_worker_beta()` --calls--> `T2WorkerBeta`  [EXTRACTED]
  main.py → x_agents/t2_worker_beta.py
- `get_t1_worker_alpha()` --calls--> `T1WorkerAlpha`  [EXTRACTED]
  main.py → x_agents/t1_worker_alpha.py
- `get_t1_worker_beta()` --calls--> `T1WorkerBeta`  [EXTRACTED]
  main.py → x_agents/t1_worker_beta.py
- `get_t2_manager()` --calls--> `T2Manager`  [EXTRACTED]
  main.py → x_agents/t2_manager.py

## Import Cycles
- None detected.

## Communities (11 total, 7 thin omitted)

### Community 0 - "Reddit Gig Scout Scraper"
Cohesion: 0.07
Nodes (32): _env(), _extract_budget(), _extract_budget_tiered(), _fetch_arctic_shift(), fetch_posts(), filter_budget(), filter_recent(), groq_filter() (+24 more)

### Community 1 - "Database and Reward Ledger"
Cohesion: 0.09
Nodes (10): init_db(), log_reward(), EvolutionEngine, init(), init(), init(), init(), init() (+2 more)

### Community 4 - "Flask API Server Routing"
Cohesion: 0.11
Nodes (15): check_circuit_breaker(), evolve(), get_agent_score(), get_db_connection(), get_t1_manager(), get_t1_worker_alpha(), get_t1_worker_beta(), get_t2_manager() (+7 more)

### Community 7 - "GitHub Actions Automation Workflow"
Cohesion: 0.08
Nodes (23): default, description, required, type, RENDER_URL, dry_run, jobs, keepalive-and-orchestrate (+15 more)

## Knowledge Gaps
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `T2WorkerAlpha` connect `Team 2 Worker Alpha Outreach` to `Database and Reward Ledger`, `Flask API Server Routing`?**
  _High betweenness centrality (0.203) - this node is a cross-community bridge._
- **Should `Reddit Gig Scout Scraper` be split into smaller, more focused modules?**
  _Cohesion score 0.0693815987933635 - nodes in this community are weakly interconnected._
- **Why does `T2WorkerBeta` connect `Team 2 Worker Beta Outreach` to `Database and Reward Ledger`, `Flask API Server Routing`?**
  _High betweenness centrality (0.193) - this node is a cross-community bridge._
- **Should `Database and Reward Ledger` be split into smaller, more focused modules?**
  _Cohesion score 0.08686868686868687 - nodes in this community are weakly interconnected._
- **Why does `T1WorkerBeta` connect `Team 1 Worker Beta Search` to `Database and Reward Ledger`, `Flask API Server Routing`?**
  _High betweenness centrality (0.140) - this node is a cross-community bridge._
- **Should `Team 2 Worker Alpha Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.07657657657657657 - nodes in this community are weakly interconnected._
- **Should `Team 2 Worker Beta Outreach` be split into smaller, more focused modules?**
  _Cohesion score 0.08067226890756303 - nodes in this community are weakly interconnected._