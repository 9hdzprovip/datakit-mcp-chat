-- Read-only account for the MCP server (ads-mcp): database-level protection against SQL injection (issue #16).
--
-- The MCP tools never let the model write SQL and every value goes through parameters; but if a string-building
-- bug ever slips in, ads_user (table owner, may DELETE/TRUNCATE) would not stop anything. ads_reader only has
-- SELECT on the 5 tables the MCP server reads, read-only transactions by default, and time/connection limits.
--
-- Run ONCE with an account that can create roles (ads_user cannot on a native PostgreSQL):
--   Native PostgreSQL (port 5432):
--     psql -U postgres -h 127.0.0.1 -p 5432 -d ads_local -v reader_password=<password> -f db/migrations/06_mcp_reader.sql
--   PostgreSQL in Docker (ads_user is a superuser inside the container):
--     docker exec -i dac-postgres psql -U ads_user -d ads_local -v reader_password=<password> < db/migrations/06_mcp_reader.sql
-- Can be run again (to change the password or grant again). Then set MCP_PGUSER=ads_reader and MCP_PGPASSWORD
-- in .env and run: docker compose --profile chat up -d ads-mcp
-- --refresh-facts only TRUNCATEs ad_facts, so the SELECT grant is kept.

\set ON_ERROR_STOP on

SELECT 'CREATE ROLE ads_reader'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ads_reader') \gexec

ALTER ROLE ads_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    CONNECTION LIMIT 10 PASSWORD :'reader_password';
ALTER ROLE ads_reader SET default_transaction_read_only = on;
ALTER ROLE ads_reader SET statement_timeout = '60s';

GRANT CONNECT ON DATABASE ads_local TO ads_reader;
GRANT USAGE ON SCHEMA public TO ads_reader;
-- Only the tables the tools read (see ads/mcp_server/tools.py, db.py). SELECT on the parent table ad_facts is
-- enough to read its partitions through the parent.
GRANT SELECT ON ad_facts, ad_facts_refresh, advertisers, creatives, crawl_log TO ads_reader;

-- Check: can_write must be false for every table.
SELECT t AS table_name,
       has_table_privilege('ads_reader', t, 'SELECT') AS can_select,
       has_table_privilege('ads_reader', t, 'INSERT, UPDATE, DELETE, TRUNCATE') AS can_write
FROM unnest(ARRAY['ad_facts', 'ad_facts_refresh', 'advertisers', 'creatives', 'crawl_log']) AS t;
