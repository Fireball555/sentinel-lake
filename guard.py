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

# Every other piece of the query must also be on a list. Checking only function
# names missed SELECT TRANSFORM(...) USING '<command>', which runs a shell
# command but is not a function in the parser. Joins are left out on purpose:
# there is one table, and joining it to itself can run for a very long time.
ALLOWED_PARTS = (
    exp.Select, exp.Subquery, exp.With, exp.CTE, exp.From, exp.Table, exp.TableAlias,
    exp.Identifier, exp.Column, exp.Star, exp.Alias, exp.Where, exp.Group, exp.Having,
    exp.Order, exp.Ordered, exp.Limit, exp.Distinct, exp.Window, exp.Paren, exp.Tuple,
    exp.Literal, exp.Boolean, exp.Null, exp.DataType, exp.DataTypeParam, exp.Neg, exp.Not,
    exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod,
    exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is, exp.In, exp.Between, exp.Like,
)


class UnsafeSQL(ValueError):
    """The SQL was refused. The message says why."""


def check_tables(query):
    """Allow only network_logs and the names made by a WITH at the top."""
    top_with = query.find(exp.With)
    if len(list(query.find_all(exp.With))) > 1 or (top_with and top_with.parent is not query):
        raise UnsafeSQL("WITH is only allowed once, at the top.")

    # A WITH query may use only names made before it. Otherwise
    # "WITH users AS (SELECT * FROM users)" would make a real table look safe.
    allowed = {TABLE}
    inside_with = set()
    for cte in top_with.expressions if top_with else []:
        for table in cte.find_all(exp.Table):
            check_table(table, allowed)
            inside_with.add(id(table))
        allowed.add(cte.alias.lower())
    for table in query.find_all(exp.Table):
        if id(table) not in inside_with:
            check_table(table, allowed)


def check_table(table, allowed):
    if not isinstance(table.this, exp.Identifier) or table.db or table.catalog:
        raise UnsafeSQL("Only the network_logs table can be read.")
    if table.name.lower() not in allowed:
        raise UnsafeSQL(f"Table '{table.name}' is not allowed.")


def check_subqueries(query):
    """Allow a subquery only after FROM or inside WITH.

    Anywhere else it can compare the table with itself, row by row, which is
    as slow as the joins that are already refused.
    """
    for select in query.find_all(exp.Select):
        if select is query:
            continue
        parent = select.parent
        if isinstance(parent, exp.Subquery):
            parent = parent.parent
        if not isinstance(parent, (exp.From, exp.CTE)):
            raise UnsafeSQL("A subquery is only allowed after FROM.")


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

    check_tables(query)
    check_subqueries(query)
    for node in query.walk():
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name.replace("_", "") not in ALLOWED_FUNCTIONS:
                raise UnsafeSQL(f"Function '{name}' is not allowed.")
        elif type(node) not in ALLOWED_PARTS:
            raise UnsafeSQL(f"'{type(node).__name__}' is not allowed.")

    # Cap the rows: add a LIMIT, or lower one that is too high.
    limit = query.args.get("limit")
    wanted = limit.expression if isinstance(limit, exp.Limit) else None
    is_small = isinstance(wanted, exp.Literal) and wanted.is_int and int(wanted.name) <= MAX_ROWS
    if not is_small:
        query = query.limit(MAX_ROWS)
    safe = query.sql(dialect="spark", comments=False)
    # Spark replaces ${env:NAME} with a real environment variable, even inside
    # quotes. common.py turns that off too, so there are two layers.
    if "${" in safe:
        raise UnsafeSQL("Variables are not allowed.")
    return safe
