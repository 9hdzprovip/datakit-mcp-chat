-- Tài khoản chỉ đọc cho MCP (ads-mcp), chống SQL injection ở tầng database (issue #16).
--
-- Tool MCP không cho mô hình viết SQL và mọi giá trị đều đi qua tham số; nhưng nếu một ngày có lỗi ghép chuỗi,
-- tài khoản ads_user (chủ sở hữu bảng, có quyền DELETE/TRUNCATE) sẽ không chặn được gì. ads_reader chỉ có
-- quyền SELECT trên đúng 5 bảng MCP đọc, mặc định transaction chỉ đọc, giới hạn thời gian và số kết nối.
--
-- Chạy MỘT LẦN bằng tài khoản có quyền tạo role (ads_user không có quyền này trên PostgreSQL cài trên máy):
--   PostgreSQL trên máy (cổng 5432):
--     psql -U postgres -h 127.0.0.1 -p 5432 -d ads_local -v reader_password=<mật khẩu> -f db/migrations/06_mcp_reader.sql
--   PostgreSQL trong Docker (ads_user là superuser trong container):
--     docker exec -i dac-postgres psql -U ads_user -d ads_local -v reader_password=<mật khẩu> < db/migrations/06_mcp_reader.sql
-- Chạy lại được (đổi mật khẩu, cấp lại quyền). Sau đó đặt MCP_PGUSER=ads_reader và MCP_PGPASSWORD trong .env
-- rồi: docker compose --profile chat up -d ads-mcp
-- --refresh-facts chỉ TRUNCATE ad_facts nên quyền SELECT vẫn giữ.

\set ON_ERROR_STOP on

SELECT 'CREATE ROLE ads_reader'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ads_reader') \gexec

ALTER ROLE ads_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    CONNECTION LIMIT 10 PASSWORD :'reader_password';
ALTER ROLE ads_reader SET default_transaction_read_only = on;
ALTER ROLE ads_reader SET statement_timeout = '60s';

GRANT CONNECT ON DATABASE ads_local TO ads_reader;
GRANT USAGE ON SCHEMA public TO ads_reader;
-- Chỉ đúng các bảng tool đọc (xem mcp_server/ads/tools.py, db.py). SELECT trên bảng cha ad_facts là đủ để
-- đọc các partition qua bảng cha.
GRANT SELECT ON ad_facts, ad_facts_refresh, advertisers, creatives, crawl_log TO ads_reader;

-- Kiểm tra: phải ra can_write = false cho mọi bảng.
SELECT t AS table_name,
       has_table_privilege('ads_reader', t, 'SELECT') AS can_select,
       has_table_privilege('ads_reader', t, 'INSERT, UPDATE, DELETE, TRUNCATE') AS can_write
FROM unnest(ARRAY['ad_facts', 'ad_facts_refresh', 'advertisers', 'creatives', 'crawl_log']) AS t;
