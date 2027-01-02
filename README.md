# SentinelLake

Ask questions about network attacks in plain English. An LLM writes the SQL, a
safety check decides whether it may run, and Spark runs it over 125,973 labelled
connections stored in Delta Lake.

It also tests a set of simple detection rules, and shows how badly most of them
do on attacks they were not written for.

```mermaid
flowchart LR
    A[NSL-KDD CSV files] -->|ingest.py| B[(Delta tables<br/>train and test)]
    B --> C[detect.py<br/>rules, scored]
    Q[Question in English] --> D[LLM writes SQL]
    D -->|no data for it| N[Declined]
    D --> E{guard.py<br/>safe?}
    E -->|yes| B
    E -->|no| F[Refused]
    B --> G[Answer in app.py]
```

![A question, the SQL the model wrote, and the answer](screenshots/01-ask-a-question.png)

![The app declining a question the data has no answer for](screenshots/02-declines-unanswerable.png)

## What I found

**Rules that look good can fail on new traffic.** Each rule looks only at how a
connection behaved, never at its label. I chose the thresholds on the training
file, then scored the rules on the separate test file.

| Rule | Precision (train) | Recall (train) | Precision (test) | Recall (test) |
|---|---|---|---|---|
| SYN flood | 99.8% | 83.0% | 80.5% | **30.7%** |
| ICMP flood | 98.4% | 98.7% | 99.7% | 98.6% |
| Scanning | 99.2% | 80.1% | 83.3% | **42.8%** |
| Password guessing | 54.7% | 98.1% | 98.9% | **37.9%** |
| Root access | 15.4% | 50.0% | 50.9% | 41.8% |

Precision is how many flagged connections were really that attack. Recall is how
many of the attacks were caught.

More in [findings.md](findings.md).

## The safety check

SQL written by a model is untrusted input. The first version of this project ran
it directly, so a question could have led to SQL that read other files.
`guard.py` now parses the SQL and allows only:

- one `SELECT` statement
- the `network_logs` table
- a short list of functions, such as `COUNT` and `AVG`
- a short list of SQL parts, such as `WHERE` and `GROUP BY`, and no joins
- 100 rows at most

If a query takes more than 30 seconds, the app cancels it and stops waiting.
Spark can take longer to free the processor if the query is very heavy.

**A review got past the first version of this check.** It listed the allowed
functions but not the other parts of SQL, so these were allowed:

| Query | What it could do | Fix |
|---|---|---|
| `SELECT TRANSFORM(...) USING '<command>'` | Run a shell command | Allow only listed SQL parts |
| `SELECT '${env:NAME}'` | Read an environment variable | Refuse `${`, and turn substitution off in Spark |
| The table joined to itself three times | Keep the machine busy | No joins, and a time limit |
| `WITH users AS (SELECT * FROM users)` | Read another registered table | A `WITH` may use only names made before it |

Each one is now a test.

A later review found a fifth: a subquery that compares the table with itself,
row by row, could run until the time limit. Subqueries are now allowed only after
`FROM` or inside `WITH`. This also refuses some harmless questions, such as
"longer than average".

`tests/test_guard.py` covers both safe queries and attempts to get past it. The
guard is one layer. It lowers the risk but does not prove that no other way past
exists, so the app should also run as a user with few permissions. It does not
make the answer correct either.

## Is the generated SQL right?

`eval/questions.json` has 20 questions with SQL written by hand. The evaluation
runs both and compares the results, so SQL that looks right but returns the
wrong answer counts as wrong.

```bash
python eval/run_eval.py
```

Results with `openai/gpt-oss-120b` on Groq:

| Prompt | 20 questions: correct | 5 unanswerable: declined |
|---|---|---|
| First version | 19 of 20 | not measured |
| Fix 1: explain `logged_in` | 20 of 20 | 0 of 5 |
| Fix 2: allow declining | 20 of 20 | 5 of 5 |

Re-run on 2 January 2027 with `openai/gpt-oss-120b`, after the stricter subquery
rule: 20 of 20 correct, 5 of 5 unanswerable questions declined
([`eval/results/questions.csv`](eval/results/questions.csv)).

**Fix 1.** The miss was "How many normal connections were logged in?". The
model read "logged" as "recorded", left out `logged_in = 1`, and returned 67,343
instead of 47,857. The SQL ran without an error, so only the comparison caught
it. The fix explains what `logged_in` means and tells the model not to drop any
condition from the question.

**Fix 2.** `eval/unanswerable.json` has 5 questions the table has no data for,
such as "Which IP address sent the most attacks?". Before this fix the model
never said so. Twice it answered something else: "rows in the users table"
became a count of `network_logs`, and "average CPU load" became `AVG(NULL)`.
The other three invented columns and failed. The prompt now lets the model reply
`NOT_ANSWERABLE`, and the app says the data cannot answer the question.

Both fixes were written after seeing the failures and tested on the same
questions. Fix 2 even names most of the missing data (IP addresses, dates,
users, locations) that the 5 questions ask about; only "CPU load" is not named.
So these are optimistic numbers, not proof that the model is always right.

## Setup

You need Python 3.11 or 3.12, Java 11, 17 or 21, and a free API key from
[console.groq.com](https://console.groq.com).

```bash
git clone https://github.com/Fireball555/sentinel-lake.git
cd sentinel-lake
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then add your GROQ_API_KEY

mkdir -p data
BASE=https://raw.githubusercontent.com/Mamcose/NSL-KDD-Network-Intrusion-Detection/master
wget -P data $BASE/NSL_KDD_Train.csv $BASE/NSL_KDD_Test.csv

python ingest.py              # load both files into Delta tables
python detect.py              # score the detection rules
python -m pytest              # test the safety check and ask.py
streamlit run app.py          # open the web page
```

## Files

| File | What it does |
|---|---|
| `common.py` | Paths, column names and the Spark session |
| `ingest.py` | Loads the CSV files into Delta tables |
| `detect.py` | The detection rules and their scores |
| `guard.py` | Decides whether generated SQL may run |
| `ask.py` | Question to SQL to answer; used by the app and the evaluation |
| `app.py` | The web page |
| `eval/` | 20 questions that measure the generated SQL, and 5 it should decline |
| `tests/` | Tests for the safety check and for `ask.py`; no API key needed |

## Limits

- NSL-KDD comes from traffic simulated in the late 1990s. Modern traffic is different.
- It has no IP addresses or timestamps, so attacks cannot be traced to a source.
- It runs on one machine. It has not been tried on a cluster.
- 20 questions are enough to find mistakes, not to prove the model is reliable.

## Data

NSL-KDD, Canadian Institute for Cybersecurity, University of New Brunswick.
