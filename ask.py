"""English question -> SQL -> safety check -> result.

Used by the web app and the evaluation, so both test the same code.
Command line:  python ask.py "Which services are attacked most?"
"""

import os
import sys
import threading
import uuid

from common import get_spark, load_table
from guard import check_sql

# llama-3.3-70b-versatile was retired by Groq; gpt-oss-120b is its current
# general-purpose replacement. Set GROQ_MODEL in .env to try another model.
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

TIMEOUT_SECONDS = 30

PROMPT = """You turn questions about network traffic into Spark SQL.

There is one table, network_logs. One row is one connection.
- duration: seconds
- protocol_type: 'tcp', 'udp' or 'icmp' (always lower case)
- service: for example 'http', 'ftp', 'telnet', 'private', 'courier'
- flag: 'SF' completed normally, 'S0' no reply, 'REJ' rejected
- src_bytes, dst_bytes: bytes sent and received
- num_failed_logins: number of failed logins
- logged_in: 1 if the connection logged in successfully, else 0. A question
  about connections that "logged in" or "were logged in" means logged_in = 1
- root_shell: 1 if a root shell was opened. Normal users do this too, so it is
  not proof of an attack
- su_attempted: 0, 1 or 2
- serror_rate, same_srv_rate: fractions from 0 to 1
- label: 'normal', or the attack name:
    flooding: neptune (SYN flood), smurf, back, teardrop, pod, land
    scanning: satan, ipsweep, portsweep, nmap
    break-in: guess_passwd (password guessing), warezclient, warezmaster, imap,
              ftp_write, multihop, phf, spy
    taking root: buffer_overflow, rootkit, loadmodule, perl

An attack is any row where label <> 'normal'.
Every condition in the question must appear in the query. Do not drop one.
The table has no IP addresses, times, dates, users, hosts or locations. If the
question needs data that is not in the columns above, reply with exactly
NOT_ANSWERABLE instead of SQL.
Otherwise reply with one SELECT statement and nothing else."""


def generate_sql(client, question):
    response = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": question},
        ],
    )
    return response.choices[0].message.content


class NotAnswerable(Exception):
    """The model said the table has no data for this question."""


# The prompt tells the model to reply with this word instead of SQL when the
# question needs data the table does not have. Without it, the model tends to
# answer a different question (e.g. "rows in the users table" becomes a count
# of network_logs), which is a confident wrong answer the guard cannot catch.
NOT_ANSWERABLE = "NOT_ANSWERABLE"


class QueryTimeout(Exception):
    """The query was stopped because it ran for too long."""


def run_sql(spark, sql, timeout=TIMEOUT_SECONDS):
    """Run checked SQL, and stop it if it takes longer than `timeout` seconds."""
    context = spark.sparkContext
    group = str(uuid.uuid4())  # so that only this query is stopped
    context.setJobGroup(group, "LLM-written query", interruptOnCancel=True)
    timed_out = threading.Event()

    def stop():
        timed_out.set()
        context.cancelJobGroup(group)

    timer = threading.Timer(timeout, stop)
    timer.start()
    try:
        return spark.sql(sql).toPandas()
    except Exception as error:
        if timed_out.is_set():
            raise QueryTimeout(f"Stopped after {timeout} seconds.") from error
        raise
    finally:
        timer.cancel()


def ask(spark, client, question):
    """Return (sql, rows as a pandas DataFrame).

    Raises NotAnswerable if the model says the data cannot answer the question,
    UnsafeSQL if the guard refuses the SQL, and QueryTimeout if it runs too long.
    """
    reply = generate_sql(client, question)
    if reply.strip().strip("`.").strip().upper() == NOT_ANSWERABLE:
        raise NotAnswerable(question)
    sql = check_sql(reply)
    return sql, run_sql(spark, sql)


def groq_client():
    from dotenv import load_dotenv
    from groq import Groq

    load_dotenv()
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise SystemExit("Set GROQ_API_KEY in .env (see .env.example).")
    return Groq(api_key=key)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit('Usage: python ask.py "your question"')
    session = get_spark("SentinelLake-Ask")
    load_table(session)
    used_sql, rows = ask(session, groq_client(), " ".join(sys.argv[1:]))
    print(used_sql, "\n")
    print(rows.to_string(index=False))
