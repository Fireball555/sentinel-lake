"""Tests for ask.py that do not call the Groq API or start Spark.

A fake client returns a fixed reply, so these check only what ask() does with
the model's reply: decline, refuse, or run.
"""

import os
import sys
import threading
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ask import NotAnswerable, QueryTimeout, ask, run_sql  # noqa: E402
from guard import UnsafeSQL  # noqa: E402


class FakeClient:
    """Looks like groq.Groq just enough for generate_sql()."""

    def __init__(self, reply):
        message = SimpleNamespace(content=reply)
        response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=lambda **kwargs: response)
        )


class FakeSpark:
    """Records the SQL it was asked to run instead of running it."""

    def __init__(self):
        self.ran = []
        self.sparkContext = SimpleNamespace(
            setJobGroup=lambda *args, **kwargs: None, cancelJobGroup=lambda group: None
        )

    def sql(self, query):
        self.ran.append(query)
        return SimpleNamespace(toPandas=lambda: "rows")


@pytest.mark.parametrize(
    "reply", ["NOT_ANSWERABLE", "  NOT_ANSWERABLE.\n", "`NOT_ANSWERABLE`", "not_answerable"]
)
def test_decline_is_not_run(reply):
    spark = FakeSpark()
    with pytest.raises(NotAnswerable):
        ask(spark, FakeClient(reply), "Which IP address attacked most?")
    assert spark.ran == []


def test_unsafe_sql_is_not_run():
    spark = FakeSpark()
    with pytest.raises(UnsafeSQL):
        ask(spark, FakeClient("DROP TABLE network_logs"), "Delete everything")
    assert spark.ran == []


def test_safe_sql_runs_with_a_limit():
    spark = FakeSpark()
    sql, rows = ask(spark, FakeClient("SELECT COUNT(*) FROM network_logs"), "How many?")
    assert spark.ran == [sql]
    assert sql.endswith("LIMIT 100")
    assert rows == "rows"


def test_slow_query_is_stopped():
    stopped = threading.Event()

    def slow_query():
        assert stopped.wait(5), "the query was never cancelled"
        raise RuntimeError("job cancelled")

    spark = SimpleNamespace(
        sparkContext=SimpleNamespace(
            setJobGroup=lambda *args, **kwargs: None,
            cancelJobGroup=lambda group: stopped.set(),
        ),
        sql=lambda query: SimpleNamespace(toPandas=slow_query),
    )
    with pytest.raises(QueryTimeout):
        run_sql(spark, "SELECT 1", timeout=0.05)
