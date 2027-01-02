"""Web page: ask a question in English, see the SQL and the answer."""

import streamlit as st

from ask import NotAnswerable, QueryTimeout, ask, groq_client
from common import TABLE, get_spark, load_table
from guard import UnsafeSQL

EXAMPLES = [
    "Which services receive the most attacks?",
    "How many neptune attacks used TCP?",
    "How many connections that opened a root shell were actually attacks?",
    "How many telnet connections had at least one failed login?",
]

st.set_page_config(page_title="SentinelLake", layout="wide")


@st.cache_resource
def start():
    spark = get_spark("SentinelLake-UI")
    load_table(spark)
    total, attacks, types = spark.sql(f"""
        SELECT COUNT(*), COUNT_IF(label <> 'normal'),
               COUNT(DISTINCT IF(label <> 'normal', label, NULL))
        FROM {TABLE}
    """).first()
    return spark, groq_client(), total, attacks, types


spark, client, total, attacks, types = start()

st.title("SentinelLake")
st.caption("Ask questions about network attacks in plain English")

with st.sidebar:
    st.metric("Connections", f"{total:,}")
    st.metric("Attacks", f"{attacks / total:.1%}")
    st.metric("Attack types", types)
    st.divider()
    st.write("Try one of these")
    for example in EXAMPLES:
        if st.button(example, width="stretch"):
            st.session_state.question = example

question = st.text_input("Your question", key="question")

if question:
    try:
        with st.spinner("Writing and running the SQL..."):
            sql, rows = ask(spark, client, question)
        st.code(sql, language="sql")
        st.dataframe(rows, width="stretch")
        st.caption("The SQL was written by an AI model. Read it before you trust the answer.")
    except NotAnswerable:
        st.info(
            "This data cannot answer that. Each row is one network connection, "
            "with no IP addresses, times, users or locations."
        )
    except UnsafeSQL as error:
        st.warning(f"Refused to run the generated SQL. {error}")
    except QueryTimeout:
        st.warning("That query took too long, so it was stopped. Try a simpler question.")
    except Exception:
        st.error("That question did not work. Try wording it differently.")
