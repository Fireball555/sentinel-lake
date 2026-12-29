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
