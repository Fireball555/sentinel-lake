import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from guard import MAX_ROWS, UnsafeSQL, check_sql  # noqa: E402

SAFE = [
    "SELECT COUNT(*) FROM network_logs",
    "SELECT service, COUNT(*) AS n FROM network_logs GROUP BY service ORDER BY n DESC LIMIT 5;",
    "```sql\nSELECT label FROM network_logs\n```",
    "WITH a AS (SELECT * FROM network_logs WHERE label <> 'normal') SELECT COUNT(*) FROM a",
    "SELECT ROUND(100.0 * SUM(CASE WHEN label = 'normal' THEN 1 ELSE 0 END) / COUNT(*), 2) FROM network_logs",
    "SELECT ROUND(100.0 * COUNT_IF(label <> 'normal') / COUNT(*), 2) FROM network_logs",
    "WITH a AS (SELECT * FROM network_logs), b AS (SELECT * FROM a) SELECT COUNT(*) FROM b",
    "SELECT COUNT(*) FROM (SELECT DISTINCT service FROM network_logs) AS s",
    "SELECT label, COUNT(*) * 100.0 / SUM(COUNT(*)) OVER () FROM network_logs GROUP BY label",
    "SELECT COUNT(*) FROM network_logs WHERE duration BETWEEN 1 AND 5 AND service LIKE 'ftp%'",
    "SELECT AVG(IF(label <> 'normal', 1, 0)) FROM network_logs WHERE flag = 'S0' OR logged_in = 1",
]

UNSAFE = [
    "DROP TABLE network_logs",
    "DELETE FROM network_logs",
    "INSERT INTO network_logs SELECT * FROM network_logs",
    "CREATE TABLE x AS SELECT * FROM network_logs",
    "SELECT 1 FROM network_logs; DROP TABLE network_logs",
    "SELECT * FROM users",
    "SELECT * FROM other_db.network_logs",
    "SELECT * FROM csv.`/etc/passwd`",
    "SELECT * FROM text.`.env`",
    "SELECT java_method('java.lang.System', 'getenv', 'GROQ_API_KEY') FROM network_logs",
    "SELECT reflect('java.lang.System', 'getenv') FROM network_logs",
    "SELECT (SELECT MAX(value) FROM text.`.env`) FROM network_logs",
    "SELECT * FROM read_files('/etc/passwd')",
    "SET spark.sql.shuffle.partitions = 1",
    "SHOW TABLES",
    # Found in a review on 2 Jan 2027: the first guard allowed all of these.
    "SELECT TRANSFORM(label) USING 'cat .env' AS (x STRING) FROM network_logs",
    "SELECT TRANSFORM(label) USING 'cat .env' AS (x STRING) FROM (SELECT label FROM network_logs)",
    "SELECT '${env:GROQ_API_KEY}' AS k FROM network_logs",
    "SELECT COUNT(*) FROM network_logs a CROSS JOIN network_logs b CROSS JOIN network_logs c",
    "SELECT COUNT(*) FROM network_logs a, network_logs b",
    "WITH users AS (SELECT * FROM users) SELECT * FROM users",
    "SELECT * FROM (WITH users AS (SELECT * FROM users) SELECT * FROM users)",
    # Other ways in, tried while fixing those.
    "SELECT * FROM network_logs LATERAL VIEW explode(array(1, 2)) t AS x",
    "SELECT label FROM network_logs UNION ALL SELECT name FROM users",
    # Subqueries outside FROM, which can compare the table with itself.
    "SELECT (SELECT COUNT(*) FROM network_logs b WHERE b.duration < a.duration) FROM network_logs a",
    "SELECT COUNT(*) FROM network_logs WHERE duration > (SELECT AVG(duration) FROM network_logs)",
    "SELECT COUNT(*) FROM network_logs WHERE label IN (SELECT label FROM network_logs)",
    "I cannot answer that question.",
    "",
]


@pytest.mark.parametrize("sql", SAFE)
def test_safe_sql_is_allowed(sql):
    assert "LIMIT" in check_sql(sql)


@pytest.mark.parametrize(
    "ending, expected",
    [("", MAX_ROWS), (" LIMIT 5", 5), (" LIMIT 999999", MAX_ROWS)],
)
def test_rows_are_capped(ending, expected):
    assert check_sql("SELECT label FROM network_logs" + ending).endswith(f"LIMIT {expected}")


@pytest.mark.parametrize("sql", UNSAFE)
def test_unsafe_sql_is_refused(sql):
    with pytest.raises(UnsafeSQL):
        check_sql(sql)
