# Local PostgreSQL Database Design

## 1. Overview

**Project:** Ads Data Analytics with LLM & MCP  
**Week:** 01 – Foundation & Database Design  
**Database:** PostgreSQL 17  
**Environment:** Docker Desktop + pgAdmin 4  
**Status:** Draft – Pending source schema validation and mentor review

### 1.1. Objective

Design a local PostgreSQL database to store advertising data retrieved from Google BigQuery.

The database will support:

- Storing advertiser and advertising creative information.
- Managing relationships between creatives and geographic regions.
- Updating existing records without creating duplicates.
- Tracking data crawling activities.
- Providing structured data for future MCP tools and business queries.

During Week 1, the focus is on database design, environment setup, and basic SQL testing. The actual BigQuery-to-PostgreSQL crawler will be implemented in a later phase.

### 1.2. Architecture

```text
Google BigQuery
     |
     | Read source data
     v
Python Crawler (Future Phase)
     |
     | Transform + UPSERT
     v
PostgreSQL (Docker)
     |
     +---- pgAdmin 4 (Database Management)
     |
     +---- MCP Server (Future Phase)
                |
                v
             LLM Client
```

PostgreSQL runs inside a Docker container. pgAdmin runs locally on Windows and connects to the database through a mapped TCP port.

## 2. Database Configuration

| Property | Value |
|---|---|
| Database engine | PostgreSQL 17 |
| Deployment | Docker Compose |
| Container | dac-postgres |
| Database name | ads_local |
| Database user | ads_user |
| Host | 127.0.0.1 |
| Host port | 5433 |
| Container port | 5432 |
| Persistent storage | Docker named volume |

The database configuration is defined in `compose.yaml`.

Credentials are managed through local environment variables and should not be committed to Git.

## 3. Database Schema

The proposed database consists of four tables:

1. `advertisers`
2. `creatives`
3. `creative_regions`
4. `crawl_log`

The initial schema is designed for data exploration and local testing. Column definitions must be validated against the actual BigQuery dataset before the crawler is implemented.

### 3.1. Table: advertisers

**Purpose:** Store basic information about advertisers.

| Column | Data Type | Constraint | Description |
|---|---|---|---|
| advertiser_id | TEXT | PRIMARY KEY | Unique advertiser identifier |
| advertiser_name | TEXT | NULLABLE | Advertiser name |
| created_at | TIMESTAMPTZ | DEFAULT NOW() | Local record creation timestamp |
| updated_at | TIMESTAMPTZ | DEFAULT NOW() | Local record update timestamp |

**Design considerations:**

- `advertiser_id` must uniquely identify an advertiser.
- An advertiser can have multiple creatives.
- `advertiser_name` may be NULL if the source does not provide a name.
- `created_at` and `updated_at` are local metadata, not advertising event timestamps.

### 3.2. Table: creatives

**Purpose:** Store advertising creative information.

| Column | Data Type | Constraint | Description |
|---|---|---|---|
| creative_id | TEXT | PRIMARY KEY | Unique creative identifier |
| advertiser_id | TEXT | FOREIGN KEY, NOT NULL | References advertisers |
| ad_format | TEXT | NULLABLE | Creative format, if available |
| first_shown | DATE | NULLABLE | First shown date, if available |
| last_shown | DATE | NULLABLE | Last shown date, if available |
| updated_at | TIMESTAMPTZ | DEFAULT NOW() | Local record update timestamp |

**Relationship:**

`creatives.advertiser_id` references `advertisers.advertiser_id`.

One advertiser can have many creatives.

The source must be checked to confirm that each creative has a stable ID and can be linked to an advertiser.

The fields `ad_format`, `first_shown`, and `last_shown` are provisional until verified against the BigQuery schema.

### 3.3. Table: creative_regions

**Purpose:** Store the geographic regions associated with advertising creatives.

| Column | Data Type | Constraint | Description |
|---|---|---|---|
| creative_id | TEXT | PRIMARY KEY (composite), FOREIGN KEY | References creatives |
| region_code | TEXT | PRIMARY KEY (composite) | Geographic region code |

**Primary Key:** `(creative_id, region_code)`

Example:

| creative_id | region_code |
|---|---|
| C001 | DE |
| C001 | FR |
| C002 | AT |

A single creative may be associated with multiple regions.

The composite primary key prevents duplicate associations between the same creative and region.

If the source stores regions as an ARRAY, the crawler will transform each array element into a separate row.

The exact meaning and format of region codes must be confirmed using source documentation.

### 3.4. Table: crawl_log

**Purpose:** Track data crawling executions.

| Column | Data Type | Constraint | Description |
|---|---|---|---|
| crawl_id | BIGINT | PRIMARY KEY, IDENTITY | Unique crawl execution ID |
| started_at | TIMESTAMPTZ | DEFAULT NOW() | Crawl start timestamp |
| finished_at | TIMESTAMPTZ | NULLABLE | Crawl completion timestamp |
| status | TEXT | CHECK | running, success, failed |
| rows_fetched | INTEGER | DEFAULT 0 | Number of records fetched |
| error_message | TEXT | NULLABLE | Error details when a crawl fails |

Example:

| crawl_id | status | rows_fetched |
|---|---|---|
| 1 | success | 500 |
| 2 | failed | 0 |

This table is internal operational metadata. It is not sourced from BigQuery.

Additional fields, such as crawl parameters, rows inserted and rows updated, may be introduced during crawler implementation.

## 4. Database Relationships

```text
advertisers
    |
    | 1:N
    v
creatives
    |
    | 1:N
    v
creative_regions


crawl_log
    |
    +-- Independent execution history
```

**Foreign key constraints:**

- `creatives.advertiser_id` → `advertisers.advertiser_id`
- `creative_regions.creative_id` → `creatives.creative_id`

The relationship between creatives and regions uses `ON DELETE CASCADE`, so deleting a creative also removes its region associations.

The database does not automatically delete an advertiser's creatives.

## 5. UPSERT Strategy

### 5.1. Objective

Avoid duplicate records when the crawler processes the same source data multiple times.

PostgreSQL supports UPSERT using:

```sql
INSERT INTO ...
ON CONFLICT (...)
DO UPDATE SET ...;
```

### 5.2. Advertiser UPSERT

```sql
INSERT INTO advertisers (
    advertiser_id,
    advertiser_name
)
VALUES ('ADV001', 'ABC Company')
ON CONFLICT (advertiser_id)
DO UPDATE SET
    advertiser_name = EXCLUDED.advertiser_name,
    updated_at = NOW();
```

**Rules:**

- Insert if `advertiser_id` does not exist.
- Update if `advertiser_id` already exists.
- Avoid creating duplicate advertisers.

This example assumes the source provides a complete advertiser name. For partial source records, NULL handling must be defined before implementation.

### 5.3. Creative UPSERT

```sql
INSERT INTO creatives (
    creative_id,
    advertiser_id,
    ad_format,
    first_shown,
    last_shown
)
VALUES (
    'C001',
    'ADV001',
    'IMAGE',
    '2026-09-01',
    '2026-09-30'
)
ON CONFLICT (creative_id)
DO UPDATE SET
    advertiser_id = EXCLUDED.advertiser_id,
    ad_format = EXCLUDED.ad_format,
    first_shown = EXCLUDED.first_shown,
    last_shown = EXCLUDED.last_shown,
    updated_at = NOW();
```

The referenced advertiser must exist before inserting the creative.

The example uses test values only.

### 5.4. Creative Region UPSERT

```sql
INSERT INTO creative_regions (
    creative_id,
    region_code
)
VALUES ('C001', 'DE')
ON CONFLICT (creative_id, region_code)
DO NOTHING;
```

**Rules:**

- Do not insert duplicate creative-region pairs.
- If the source provides a complete region list, synchronize associations against that complete list.
- Do not delete existing regions when only partial or incremental source data is available.
- Use transactions when replacing region associations.

### 5.5. Crawl Log Strategy

Each crawler execution creates a new `crawl_log` record.

The record is updated when that execution succeeds or fails.

Different executions must not overwrite one another.

## 6. Index Strategy

The proposed indexes are:

| Index | Table | Column | Purpose |
|---|---|---|---|
| idx_creatives_advertiser | creatives | advertiser_id | Find creatives by advertiser |
| idx_creatives_first_shown | creatives | first_shown | Filter creatives by date |
| idx_regions_region_code | creative_regions | region_code | Find creatives by region |
| idx_crawl_log_started_at | crawl_log | started_at | Review execution history |

Primary keys automatically create unique indexes in PostgreSQL.

Foreign key constraints do not automatically create an index on the referencing column.

Indexes will be reviewed based on actual query patterns and table sizes. An index should not be retained without a useful access pattern.

## 7. Data Mapping and Limitations

### 7.1. Proposed Source Mapping

| PostgreSQL target | BigQuery source | Status |
|---|---|---|
| advertisers.advertiser_id | Advertiser identifier | To verify |
| advertisers.advertiser_name | Advertiser name | To verify |
| creatives.creative_id | Creative identifier | To verify |
| creatives.advertiser_id | Advertiser reference | To verify |
| creatives.ad_format | Creative format | To verify |
| creatives.first_shown | First shown field | To verify |
| creatives.last_shown | Last shown field | To verify |
| creative_regions.region_code | Region element | To verify |
| crawl_log.* | Local crawler metadata | Internal |

Actual source column names, types, NULL behavior, and nested fields must be confirmed using the BigQuery data dictionary.

### 7.2. Data Limitations

The currently proposed design does not assume that the source contains:

- Daily impression counts.
- Daily click counts.
- Conversion counts.
- Advertising spend.
- Daily revenue, CTR, CPC, CPM or ROAS.

Date fields such as `first_shown` and `last_shown` must not be interpreted as daily impression statistics.

Business questions and MCP tools must be based only on metrics that are actually supported by the source dataset.

### 7.3. Data Quality Rules

- Preserve stable source identifiers.
- Reject or quarantine records missing required identifiers.
- Validate foreign key references before loading child records.
- Preserve NULL values where the source provides incomplete information.
- Deduplicate region associations.
- Avoid inventing missing metrics.
- Record errors and execution outcomes in `crawl_log`.

## 8. Local Testing

### 8.1. Environment Validation

PostgreSQL is configured to run through Docker Compose and is managed using pgAdmin 4.

Basic verification commands:

```powershell
docker compose ps
docker compose logs postgres
```

### 8.2. Database Tests

The following checks are included in the local test plan:

1. Verify all four tables exist.
2. Verify primary and foreign key constraints.
3. Verify indexes exist.
4. Insert a test advertiser.
5. Insert a test creative linked to the advertiser.
6. Insert multiple regions for one creative.
7. Test UPSERT with an existing advertiser ID.
8. Execute a JOIN query to verify table relationships.

Sample query:

```sql
SELECT
    a.advertiser_name,
    c.creative_id,
    r.region_code
FROM advertisers a
JOIN creatives c
    ON a.advertiser_id = c.advertiser_id
JOIN creative_regions r
    ON c.creative_id = r.creative_id;
```

All sample records are for local testing and do not represent actual BigQuery records.

## 9. Next Steps

- Confirm the BigQuery source schema and field meanings.
- Finalize source-to-target mapping.
- Validate the unique identifier strategy.
- Review the proposed schema with the mentor.
- Implement the BigQuery-to-PostgreSQL crawler in a later phase.
- Add transaction handling, logging and retry behavior.
- Test idempotent data synchronization.
- Integrate PostgreSQL with read-only MCP tools.

## 10. Conclusion

The proposed PostgreSQL schema provides a foundation for locally storing and querying advertising data.

The design focuses on relational integrity, duplicate prevention, simple data retrieval, and crawl execution tracking.

The schema is a draft until the actual BigQuery fields, identifiers and data constraints have been validated.

**Deliverables:**

- Docker Compose configuration.
- PostgreSQL schema initialization SQL.
- Database design documentation.
- Local SQL test results.
