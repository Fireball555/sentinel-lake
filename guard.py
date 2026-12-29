"""Check SQL written by the LLM before Spark runs it.

The model's output is untrusted: a question can talk it into writing something
harmful. So the SQL is parsed, and only one plain SELECT over `network_logs` is
allowed. The check is code, not another instruction in the prompt.
"""

import sqlglot
from sqlglot import exp

from common import TABLE

MAX_ROWS = 100

# Only these functions may be called. A list of allowed names is safer than a
# list of banned ones: Spark has functions such as java_method() that run code.
ALLOWED_FUNCTIONS = {
    "abs", "avg", "case", "cast", "coalesce", "count", "countif", "if", "lower",
    "max", "min", "nullif", "round", "stddev", "sum", "upper", "and", "or",
    "trycast",
}


class UnsafeSQL(ValueError):
    """The SQL was refused. The message says why."""


def check_sql(sql):
    """Return SQL that is safe to run, or raise UnsafeSQL."""
    text = sql.strip()
    if text.startswith("```"):  # models often add a code fence even when told not to
        text = text.strip("`").strip()
        if text.lower().startswith("sql"):
            text = text[3:]

    try:
        statements = [s for s in sqlglot.parse(text, read="spark") if s is not None]
    except sqlglot.errors.SqlglotError as error:
        raise UnsafeSQL("This is not valid SQL.") from error

    if len(statements) != 1:
        raise UnsafeSQL("Exactly one statement is allowed.")
    query = statements[0]
    if not isinstance(query, exp.Select):
        raise UnsafeSQL("Only SELECT is allowed.")

    own_names = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier) or table.db or table.catalog:
            raise UnsafeSQL("Only the network_logs table can be read.")
        if table.name.lower() not in own_names | {TABLE}:
            raise UnsafeSQL(f"Table '{table.name}' is not allowed.")

    for node in query.walk():
        if isinstance(node, (exp.Into, exp.Command, exp.DML)) and not isinstance(node, exp.Select):
            raise UnsafeSQL("Only reading data is allowed.")
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name.replace("_", "") not in ALLOWED_FUNCTIONS:
                raise UnsafeSQL(f"Function '{name}' is not allowed.")

    # Cap the rows: add a LIMIT, or lower one that is too high.
    limit = query.args.get("limit")
    wanted = limit.expression if isinstance(limit, exp.Limit) else None
    is_small = isinstance(wanted, exp.Literal) and wanted.is_int and int(wanted.name) <= MAX_ROWS
    if not is_small:
        query = query.limit(MAX_ROWS)
    return query.sql(dialect="spark")
