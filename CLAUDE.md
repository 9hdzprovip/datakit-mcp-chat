# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

DAC internship project (8 weeks): a chat app that answers natural-language questions about ad data via LLM tool calling + MCP.

```text
BigQuery (public Google Ads Transparency Center) → Python crawler → local PostgreSQL
Chat app → MCP server → local PostgreSQL
```

The MCP server only queries the local database; only the crawler talks to BigQuery. Week 1 (source analysis, schema, 15 business queries, verification) is done. Week 2 = crawler v1 (small pilot sample, UPSERT, reconcile with BigQuery, measure local size before full load) + a first "hello" MCP server. The October scope is fully loaded (crawl 11, 45.5M region rows, ~17 GB). Week 3: the MCP server has 3 read-only tools (`data_info`, `ads_stats` = measure × group_by × filters from fixed catalogs, `ads_lookup`) reading the flat table `ad_facts`; it runs in the `ads-mcp` container (Docker Compose profile `chat`) for LibreChat (port 3080). From 27/11 LibreChat is the only chat UI; the week 3 Streamlit app (`chat_app/`) was removed on 16/12 (see git history); its MCP HTTP client lives on as `scripts/ops/mcp_client.py` for `scripts/ops/mcp_smoke.py`. Week 4 (issue #16): `ads/mcp_server/server.py` only creates the server and registers tools; next to it: `catalog`, `params`, `queries` = pure SQL builders, `db` = `run()` (runner with timeout/cache/slow-query memo in `common/readonly_db.py`), `tools`, `instructions`. Tools paginate (`offset`, `page`; 50 rows/page, 20 for creatives), split by region when `region` is a group dimension (`AUTO_SPLIT`, chosen by `scripts/bench/split.py`), and on timeout return a split plan (`split_plan`) instead of a bare error. `ads-mcp` should connect as the read-only role `ads_reader` (`db/migrations/06_mcp_reader.sql`, `MCP_PGUSER`/`MCP_PGPASSWORD` in `.env`); tests patch `ads.mcp_server.db.run`. Week 5: `share_percent`/`total` are only returned when each ID sits in exactly one row of the denominator (`share_overlap` in `queries.py`); one-dimension overlapping results get `percent_of_ids` + `id_total` instead (computed in SQL; a `calculate` tool was tried and dropped, see `docs/week05/progress.md`). Too-heavy `ads_stats` calls (timeout, or a `KNOWN_HEAVY` combo in `catalog.py` measured >50 s on the unfiltered scope, rejected without running) return a part-by-part plan (`split_plan` → `parts`, `merge_rule`, `if_still_too_slow`): the model answers part 1 only and the user types "tiếp" (next part) or "tất cả" (the rest). `ads_export` (added 17/12) takes the same arguments as `ads_stats` but writes every group (up to `MAX_EXPORT_ROWS` = 1M) to a CSV via `COPY` (`db.export_csv`, read-only, same 50 s timeout) in `ADS_EXPORT_DIR` (default temp dir) and returns a link served by the custom route `GET /exports/<name>` on the same port (name regex-checked, 24 h TTL); `MAX_OFFSET` stays 1000. `python -m scripts.ads.eval_chatbot --set holdout` is a held-out question set used only for measuring, never for tuning prompts. Current status lives in `docs/week05/progress.md` (week 4: `docs/week04/progress.md`, week 3: `docs/week03/progress.md`); the week 3 summary for the mentor is `docs/week03/report.md`. `ad_facts` stays partitioned by region only: a `first_shown` sub-partition was measured and rejected (`docs/week03/tool-design.md`).

Week 6 (branch `feat/week06-datakit`, plan `docs/week06/plan.md`, status `docs/week06/progress.md`): `datakit/` is a dataset-agnostic version of the chatbot. Each dataset is described only by `datasets/<name>/model.yaml` (entities, relationships, measures, dimensions) + `source.yaml`; `datakit/` must not contain any dataset's table/column names (a test greps for thelook's). `python -m datakit profile|check|estimate|snapshot|load|reconcile|serve|eval <name>`: snapshot reads tables without `where` via free `tabledata.list` (no query job), tables with `where` need `--execute`; load goes into PostgreSQL schema `ds_<name>` with `load_log` and grants SELECT to the read-only MCP role. `compiler/` turns measures × group_by × filters into SQL and handles fan-out (DISTINCT per group and base key, no share_percent when a row can sit in several groups). MCP tools: `describe`, `query`, `export` (CSV + download link via `GET /exports/<name>`, `common/csv_export.py`; base URL from `DATAKIT_EXPORT_BASE_URL` per service in compose), `records`, `values` (service `thelook-mcp`, host port 8001, LibreChat server `thelook`). New datasets go through the skill `.claude/skills/dataset-onboard/` (state in `datasets/<name>/status.md`). First dataset: `bigquery-public-data.thelook_ecommerce` (7 tables); second: `google_political_ads` (4 tables, composite keys). Do not touch the ads code from this work.

AI kit (overview + work-area map `docs/week06/ai-kit.md`): skills `dataset-onboard`, `datakit-extend` (generic engine change + tests + reconcile every dataset), `dataset-eval`, `crawl-data` (ads crawl, stops before paid steps), `mcp-tool` (add/change an MCP tool, ads or datakit), `librechat-tune` (one change at a time, measured before/after), `local-deploy` (compose build/restart + 4 checks); agents in `.claude/agents/` (`model-reviewer`, `data-auditor`, `reconcile-writer`, `eval-analyst`, `mcp-tester`, `stack-doctor`, `user-questions`, `eval-writer` — the last two write new holdout questions and independent `answer_sql` without reading model.yaml or the compiler); rules in `.claude/rules/` (cost, privacy, datakit core, eval integrity, docker-local); hook `.claude/hooks/guard.py` (asks approval for `--execute`/`bq query` and Docker volume deletion, denies staging `.env` files, asks before editing ads code or `.env`, runs the core-leak test after editing `datakit/*.py`; tests in `tests/test_repo/test_guard_hook.py`). `python -m scripts.ops.mcp_smoke --server ads|thelook|political_ads [--call tool json] [--cases f.json]` calls live MCP tools over HTTP (no model tokens). Measures may declare `scope: {<dimension>: <value>}` (all rows already in that group): the compiler drops a redundant eq/in filter for them and `datakit reconcile` verifies filtered == unfiltered. Read-only SQL on a loaded dataset: `python -m datakit sql <name> "SELECT ..."` (read-only session, `search_path=ds_<name>`).

Repository layout (week 8 refactor, issue #48; details, "where do I change X" and the old -> new path table in `docs/guides/architecture.md`):
- `ads/` = ads chatbot (`crawler/`, `mcp_server/`), `datakit/` = generic engine, `common/` = code both use (`settings`, `readonly_db`, `csv_export`, `mcp_http`, `librechat`). Direction: `scripts` -> `ads`, `datakit` -> `common`; `ads` and `datakit` never import each other (`tests/test_repo/test_dependencies.py`).
- Run everything from the repo root with `python -m` (`scripts.<group>.<name>`, `ads.mcp_server`, `datakit`); no `sys.path` patches.
- Changing `common/` affects all 4 MCP images: rebuild all of them.
- Weekly docs (`docs/week01`-`docs/week07`) are historical and keep the old paths.

Crawler layout: `scripts/ads/crawl.py` (CLI, three modes) and `ads/crawler/`:
- Pilot: `source.py` (preview read) → `transform.py` (pure filtering, mirrors `sql/source_scope.sql` in Python; raises `DataConflict`) → `load.upsert`.
- Full load: `snapshot.py` runs `sql/snapshot_scope.sql` once (no destination table: the project is a BigQuery Sandbox with a 10 GB storage cap) and streams the 24h anonymous result via Storage Read API into `data/snapshots/scope_<regions>_<from>_<to>/snapshot.parquet` + `manifest.json` (gitignored; refuses to re-scan if a manifest exists). `bulk.py` COPYs the Parquet into a temp `stg_scope`, rebuilds `creative_page_url` from the `creative_page_url_override` encoding, checks conflicts in SQL, bulk-UPSERTs, drops/recreates secondary indexes.
- `facts.py` rebuilds `ad_facts` (DDL `db/migrations/05_facts.sql`, partitioned by region; ~22 min) right after `--load-snapshot`: one row per in-scope region record with creative/advertiser attributes copied in, plus `region_count`, `region_set`, `is_primary` (one row per creative, to count distinct creatives with COUNT(*)). MCP tools read only this. `scripts/ads/check_facts.py` compares `ads_stats` with the week 2 `agg_*` tables (`aggregates.py`, still built by `--refresh-aggregates` for comparison only).
- `load.py` holds column lists and `upsert_sql()` shared by both paths, plus `crawl_log` helpers. Snapshot column order (`snapshot.SNAPSHOT_COLUMNS`) must match `bulk.STAGING_DDL`.

Language: GitHub issues, PRs, commits and code comments/docstrings are written in English (mentor request, 23/12). Docs, README, script messages and everything the chatbots read or say (tool docstrings in `ads/mcp_server/tools.py`, instructions, error messages) stay in Vietnamese.

## Commands

Windows / PowerShell, run from repo root. BigQuery access uses ADC (`gcloud auth application-default login`), billing project `bigquery-learning-513215` (hard-coded in the scripts).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Local PostgreSQL: connection comes from PG* vars in .env (see .env.example, gitignored)
#   personal machine: docker compose up -d   -> 127.0.0.1:5433 (also needs POSTGRES_PASSWORD)
#   company machine:  native PostgreSQL 18   -> 127.0.0.1:5432 (holds the full load); Docker is also
#                     available there and runs the `chat` profile (ads-mcp, LibreChat) plus dac-postgres
# Existing databases need db/migrations/*.sql applied by hand (01_schema.sql only runs on fresh init).

# Crawler
.\.venv\Scripts\python.exe -m scripts.ads.crawl --pilot 1000 --dry-run     # preview API, free
.\.venv\Scripts\python.exe -m scripts.ads.crawl --snapshot                  # dry run only (~73.8 GB)
.\.venv\Scripts\python.exe -m scripts.ads.crawl --snapshot --execute        # PAID: scans source once, ask first
.\.venv\Scripts\python.exe -m scripts.ads.crawl --load-snapshot [--limit N] [--truncate-first]  # reads local Parquet only, ~1.5 h for full scope
.\.venv\Scripts\python.exe -m scripts.ads.crawl --refresh-facts        # rebuild ad_facts only (~22 min)
.\.venv\Scripts\python.exe -m scripts.ads.crawl --refresh-aggregates   # week 2 agg_* tables, for comparison only
.\.venv\Scripts\python.exe -m scripts.ads.check_facts                  # ads_stats vs agg_* on Q01-Q15, with timings

# Reconcile ads data with the source
.\.venv\Scripts\python.exe -m scripts.ads.reconcile [--execute]             # Q01/05/08/10/14 BigQuery vs local
.\.venv\Scripts\python.exe -m scripts.ads.reconcile --parquet               # same check against the local Parquet (free; temp table expires after 24h)

# LibreChat test (needs profile `chat` up + LIBRECHAT_TEST_EMAIL/PASSWORD of a test account; spends model tokens)
.\.venv\Scripts\python.exe -m scripts.ads.eval_chatbot --output data/librechat_test/results.json

# Week 3 benchmark: DE copy of ad_facts sub-partitioned by first_shown (bench_de_fs, ~3.8 GB) vs ad_facts
.\.venv\Scripts\python.exe -m scripts.bench.subpartition --build | --rounds 3 | --drop

# Tests (unittest, no DB/BigQuery needed)
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m unittest tests.test_ads.test_transform.ExtractTest.test_period_overlap_includes_boundaries

# mcp SDK is 2.x: FastMCP was renamed MCPServer (mcp.server.mcpserver)

# Source checks (print to screen; add --output file.json to save)
.\.venv\Scripts\python.exe -m scripts.source_check.profile_source --sample-size 100   # preview API, no query job
.\.venv\Scripts\python.exe -m scripts.source_check.estimate_scope                     # dry run of sql/source_scope.sql
.\.venv\Scripts\python.exe -m scripts.source_check.validate_business_queries          # dry run Q01–Q15
.\.venv\Scripts\python.exe -m scripts.source_check.verify_source                      # dry run only by default
```

There is no linter or build step. CI (`.github/workflows/tests.yml`) runs the unit tests on Python 3.13 for every PR and push to main; tests must stay free of DB, BigQuery and API keys. On the company machine PowerShell blocks `.ps1` scripts, so use cmd (or `gcloud.cmd`).

### Cost safety (important)

The source table is ~73 GB per scan, not partitioned, so region/date filters do **not** reduce bytes scanned. All scripts default to preview API or `dry_run=True`. `verify_source.py --execute` runs real paid queries (budget `--max-bytes`, default 80e9) and refuses to overwrite an existing `--output` report. Never run `--execute` or any non-dry-run BigQuery query without explicit user approval. Crawler runs must dry-run first and set `maximum_bytes_billed = 80000000000`.

## Architecture

- **`sql/source_scope.sql`** is the single source of truth for the crawl scope: unnests `creative_stats.region_stats`, filters `region_code IN UNNEST(@regions)` and keeps region records whose `first_shown`–`last_shown` overlaps `[@start_date, @end_date]` (inclusive). v1 scope: DE/FR/ES, October 2026. Dates in the source are strings → parsed with `SAFE.PARSE_DATE`.
- **`docs/week01/business-questions.md`** is both documentation and executable input: `validate_business_queries.load_queries()` parses it, requiring the first ```sql block to equal `WITH scoped AS (` + `source_scope.sql` (trailing `;` stripped) + `)`, followed by exactly `## Q01.` … `## Q15.` headings each with one ```sql block. If you change `source_scope.sql`, update that common block in the doc too, or the scripts raise.
- **`verify_source.py`** imports `load_queries`, materializes the scope into a BigQuery session temp table `_SESSION.scoped`, runs `sql/source_quality.sql` (key uniqueness / data quality checks against that temp table) and Q01–Q15, then cross-checks totals in `reconcile()`. Results are recorded in `docs/week01/verification-results.md`.
- **`db/init/01_schema.sql`** runs automatically only on first container init (empty `postgres_data` volume); schema changes require recreating the volume or a manual migration. Tables: `advertisers` → `creatives` → `creative_regions` (PK `(creative_id, region_code)`, cascade delete) + `crawl_log`. `creatives.first_shown/last_shown` are legacy columns the crawler leaves NULL — per-region dates live in `creative_regions`.
- Source → local column mapping is in `docs/week01/bigquery-data-dictionary.md` / `database-design.md` (e.g. `advertiser_disclosed_name` → `advertiser_name`, `ad_format_type` → `ad_format`, `advertiser_verification_status` → `verification_status`).

### Crawler UPSERT rules (from `docs/week01/database-design.md`)

- UPSERT by key; set `updated_at` explicitly. For regions, refresh dates and both `times_shown_*_bound` on reload (no `DO NOTHING`).
- Fetched fields overwrite old values, including NULL; don't touch fields not fetched. Don't delete old regions on partial crawls.
- If one key has multiple differing source records, stop/log an error — never pick arbitrarily.
- Each crawl run inserts its own `crawl_log` row, then updates it to `success`/`failed`.
- Count and log rows with invalid dates before filtering/loading.
