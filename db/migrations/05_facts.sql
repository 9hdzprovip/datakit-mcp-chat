-- Bảng phẳng cho MCP tool (crawler/facts.py): mỗi dòng là một bản ghi vùng trong phạm vi, kèm sẵn
-- thuộc tính creative và nhà quảng cáo, để tool đếm/lọc/nhóm linh hoạt mà không phải JOIN bảng
-- creatives (9,8 GB). Dữ liệu dựng lại toàn bộ sau mỗi lần nạp, không UPSERT.
-- Chia partition theo vùng vì gần như mọi câu hỏi đều lọc hoặc nhóm theo vùng.
-- Chạy một lần trên database đã có; crawler cũng tự chạy file này trước khi dựng bảng.

CREATE TABLE IF NOT EXISTS ad_facts (
    region_code         TEXT NOT NULL,
    creative_id         TEXT NOT NULL,
    advertiser_id       TEXT NOT NULL,
    advertiser_location TEXT,
    verification_status TEXT,
    ad_format           TEXT,
    topic               TEXT,
    ad_funded_by        TEXT,
    is_grant            BOOLEAN,
    first_shown         DATE,
    last_shown          DATE,
    lower_bound         BIGINT,
    upper_bound         BIGINT,
    -- Số vùng creative chạy trong phạm vi và tập vùng (vd. 'DE+FR'), để hỏi "chạy ở cả 3 vùng".
    region_count        SMALLINT NOT NULL,
    region_set          TEXT NOT NULL,
    -- TRUE ở đúng một dòng của mỗi creative (vùng đầu tiên trong region_set): đếm creative khác nhau
    -- trên toàn phạm vi bằng COUNT(*) thay vì COUNT(DISTINCT), khi bộ lọc chỉ theo thuộc tính creative.
    is_primary          BOOLEAN NOT NULL,
    PRIMARY KEY (region_code, creative_id)
) PARTITION BY LIST (region_code);

CREATE TABLE IF NOT EXISTS ad_facts_de PARTITION OF ad_facts FOR VALUES IN ('DE');
CREATE TABLE IF NOT EXISTS ad_facts_fr PARTITION OF ad_facts FOR VALUES IN ('FR');
CREATE TABLE IF NOT EXISTS ad_facts_es PARTITION OF ad_facts FOR VALUES IN ('ES');
-- Vùng khác (nếu sau này mở rộng phạm vi) vào đây thay vì làm lỗi lệnh nạp.
CREATE TABLE IF NOT EXISTS ad_facts_other PARTITION OF ad_facts DEFAULT;

-- Lần dựng gần nhất (một dòng), để data_info báo số liệu đang tính theo lượt crawl nào.
CREATE TABLE IF NOT EXISTS ad_facts_refresh (
    id            SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    crawl_id      INTEGER,
    scope_regions TEXT[] NOT NULL,
    period_start  DATE NOT NULL,
    period_end    DATE NOT NULL,
    row_count     BIGINT NOT NULL,
    refreshed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    seconds       INTEGER
);
