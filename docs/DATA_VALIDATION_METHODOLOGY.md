# Data validation methodology

Every loaded table is compared with its source by eight deterministic checks. The method is the same for
every target: local DuckDB, Unity Catalog Delta via Spark, or a Databricks SQL warehouse.

## Checks

| # | Check | How | PASS | NEEDS REVIEW | FAIL |
|---|---|---|---|---|---|
| 1 | Target exists | Catalog lookup | Present | — | Absent |
| 2 | Row count | `COUNT(*)` both sides | Equal | — | Any difference (shown as ±rows and %) |
| 3 | Column count | Target schema | Equal | — | Different |
| 4 | Schema compatibility | Target type vs the type the mapping says it should be | Same family, same or wider decimal | Exact decimal became floating point; unexpected extra columns | Missing column, narrowed decimal, family change |
| 5 | Null counts | `COUNT(*) − COUNT(col)` per column | All equal | — | Any column differs |
| 6 | Distinct counts | `COUNT(DISTINCT col)` per column | All equal | — | Any column differs |
| 7 | Aggregate totals | `SUM(CAST(col AS DOUBLE))` for non-key numerics | Relative diff ≤ 1e-9 | ≤ 1e-6 (floating-point noise) | > 1e-6 |
| 8a | Checksum | Order-independent sum of 64-bit SHA-256 row hashes | Equal | Table exceeds 250k keys (sampled) | Different |
| 8b | Record comparison by key | Canonical rows keyed by primary key | All identical | No primary key | Missing, unexpected or changed keys, with up to 10 examples per category and column-level detail |

**Table verdict:** any FAIL gives FAIL; otherwise any NEEDS REVIEW gives NEEDS REVIEW; otherwise PASS.

## Canonical values

Engines return the same data in different Python types, so every value is canonicalised before hashing:

| Value | Canonical form |
|---|---|
| NULL, NaN, NaT, `pd.NA` | `\N` |
| Numbers | Quantised to 6 dp with trailing zeros stripped: `3`, `3.0`, `Decimal('3.00')` → `3`; `-0` → `0` |
| DATE columns | `YYYY-MM-DD` whether the driver returns a date or a midnight timestamp |
| Timestamps | ISO-8601, tz-aware values converted to UTC |
| Booleans | `true` / `false` |
| JSON objects, arrays | JSON text (`json.dumps`) |
| Intervals | `HH:MM:SS` |

The DATE rule exists because Spark returns `date` objects while DuckDB returns midnight timestamps. Without
it, healthy tables fail on Databricks. A regression test guards it.

## Why NEEDS REVIEW exists

Some differences are acceptable to one business and unacceptable to another. A `DECIMAL(18,2)` landing as
`DOUBLE` keeps today's totals within tolerance but can drift under repeated arithmetic. Lakeshift therefore
does not silently PASS it. A named owner must accept it or require a fix.

## Demo defect scenarios (simulation only)

| Table | Scenario | Caught by |
|---|---|---|
| retail.order_items | One extract file skipped (36 rows) | Row count, distincts, aggregates, checksum, keyed diff |
| core.gl_transactions | AMOUNT landed as DOUBLE | Schema compatibility (NEEDS REVIEW) |
| public.contacts | CITEXT emails lower-cased (15 rows) | Checksum, keyed diff with column detail |
| public.activities | INTERVAL cast to NULL (100 rows) | Null counts, checksum, keyed diff |

With scenarios off, every table passes. Both outcomes are asserted by the integration tests.

## Scaling beyond the demo

For very large tables, run checks 2 to 7 per partition (for example by date) and push the row hash down to the
engine (`xxhash64`/`sha2` on Databricks, `HASH` on Snowflake, `FARM_FINGERPRINT` on BigQuery) over the same
canonical expressions. Compare partition-level sums first, then drill into mismatching partitions with the
keyed diff.
