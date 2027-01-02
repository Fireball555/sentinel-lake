"""How often is the LLM's SQL right?  python eval/run_eval.py

Each question has SQL written by hand. The model's SQL counts as correct only
if it returns the same values.

eval/unanswerable.json holds questions the table has no data for (IP addresses,
dates, other tables). For those, the right answer is to decline, and any SQL
that runs is a wrong answer. Results are saved in eval/results/, one CSV per
question file. To use another file: python eval/run_eval.py eval/unseen.json
"""

import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from ask import MODEL, NotAnswerable, ask, groq_client  # noqa: E402
from common import get_spark, load_table  # noqa: E402
from guard import UnsafeSQL  # noqa: E402


def values(frame):
    """Compare values only, so column names do not matter."""
    out = []
    for row in frame.itertuples(index=False):
        for value in row:
            try:
                out.append(round(float(value), 2))
            except (TypeError, ValueError):
                out.append(str(value).lower())
    return out


def main():
    spark = get_spark("SentinelLake-Eval")
    load_table(spark)
    client = groq_client()
    path = sys.argv[1] if len(sys.argv) > 1 else "eval/questions.json"
    with open(path) as file:
        questions = json.load(file)

    results = []
    for item in questions:
        expected = values(spark.sql(item["sql"]).toPandas())
        sql, status = "", "correct"
        try:
            sql, frame = ask(spark, client, item["q"])
            if values(frame) != expected:
                status = "wrong"
        except NotAnswerable:
            status = "declined"
        except UnsafeSQL as error:
            status = f"refused: {error}"
        except Exception as error:  # an API or SQL failure is a failed answer
            status = f"error: {type(error).__name__}"
        results.append({"set": "answerable", "question": item["q"], "status": status, "sql": sql})
        print(f"{status:<10} {item['q']}")

    with open("eval/unanswerable.json") as file:
        unanswerable = json.load(file)
    print()
    for question in unanswerable:
        sql, status = "", "answered"
        try:
            sql, _ = ask(spark, client, question)
        except NotAnswerable:
            status = "declined"
        except UnsafeSQL as error:
            status = f"refused: {error}"
        except Exception as error:
            status = f"error: {type(error).__name__}"
        results.append({"set": "unanswerable", "question": question, "status": status, "sql": sql})
        print(f"{status:<10} {question}")

    name = os.path.splitext(os.path.basename(path))[0]
    os.makedirs("eval/results", exist_ok=True)
    with open(f"eval/results/{name}.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["set", "question", "status", "sql"])
        writer.writeheader()
        writer.writerows(results)
    correct = sum(r["status"] == "correct" for r in results)
    declined = sum(r["status"] == "declined" for r in results if r["set"] == "unanswerable")
    print(f"\n{MODEL}: {correct} of {len(questions)} correct, "
          f"{declined} of {len(unanswerable)} unanswerable questions declined")
    spark.stop()


if __name__ == "__main__":
    main()
