"""Streamlit chat demo: ask a question in English, see the SQL, the result table and an explanation.

Run:  streamlit run app.py      (Ollama must be running: ollama serve)
"""
import json
import urllib.request

import pandas as pd
import streamlit as st

import agent

st.set_page_config(page_title="Flights Data Analyst", page_icon="✈️", layout="wide")

EXAMPLES = {
    "Traveler (trip and booking questions)": [
        "What is the average fare from Boston to Miami?",
        "Which airline had the most mishandled bags in total?",
        "Which airline had the highest average arrival delay in 2025?",
        "How many flights were flown on Thanksgiving Day?",
    ],
    "Airline analyst (operations and business)": [
        "Which 5 airports had the most departures?",
        "How many flights were flown by Boeing aircraft out of JFK?",
        "What was United's total operating revenue in 2025, in billions of dollars?",
        "How many flights went from LAX to SFO?",
    ],
}


COVERAGE = """\
| Table | Covers | Source |
|---|---|---|
| flights | Jan to Dec 2025, US airlines (14) | BTS on-time performance |
| aircraft, aircraft_models | FAA registry snapshot (not 2025 only) | FAA |
| airports | Airports with scheduled service | OurAirports |
| route_traffic | Jan to Dec 2025 | BTS T-100 |
| fares | **Q1 and Q2 2025 only**, 10% ticket sample | DOT DB1B |
| airline_finance | 2025 quarters, 14 airlines | DOT Form 41 / quarterly financial review |
| baggage, airline_fuel | 2025 monthly | DOT / BTS |
| complaints | **Jan to Jul 2025 only**, per airline | DOT Air Travel Consumer Reports |

All sources are public. No personal data: only aggregates. Follow-up questions use the last 3 answers in this chat.
"""


def ollama_ready():
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            names = [m["name"] for m in json.load(r)["models"]]
        return agent.MODEL in names, names
    except Exception:
        return False, []


def show_result(res):
    """Render one agent answer: explanation, SQL, table, optional chart, steps."""
    if res["finished"]:
        st.markdown(res["answer"])
    else:
        st.warning("The agent used all its steps and gave no answer. See the steps below.")
    if res["sql"]:
        st.caption("Final SQL")
        st.code(res["sql"], language="sql")
    if res["rows"] and res["columns"]:
        df = pd.DataFrame(res["rows"], columns=res["columns"])
        st.dataframe(df, hide_index=True)
        # Simple auto chart: one label column + one number column, 2 to 30 rows.
        if len(df.columns) == 2 and 2 <= len(df) <= 30 and pd.api.types.is_numeric_dtype(df.iloc[:, 1]) \
                and not pd.api.types.is_numeric_dtype(df.iloc[:, 0]):
            st.bar_chart(df.set_index(df.columns[0]).iloc[:, 0])
    c1, c2, c3 = st.columns(3)
    c1.metric("Time", f"{res['seconds']} s")
    c2.metric("SQL runs", len(res["steps"]))
    c3.metric("Self-fixes (errors)", res["errors"])
    if len(res["steps"]) > 1 or not res["finished"]:
        with st.expander("Agent steps"):
            for i, s in enumerate(res["steps"], 1):
                st.markdown(f"**Step {i}** {'✅' if s['ok'] else '❌'}")
                st.code(s["sql"], language="sql")
                st.text(s["result"][:600])


# ---------- sidebar ----------
ready, names = ollama_ready()
with st.sidebar:
    st.header("Settings")
    mode = st.radio("Adaptation method", ["rag", "few", "zero"], index=0,
                    format_func={"rag": "RAG (notes + similar examples)", "few": "Few-shot (4 fixed examples)",
                                 "zero": "Zero-shot (schema only)"}.get,
                    help="How we help the 4B model. RAG scored best in our evaluation.")
    think = st.checkbox("Thinking mode (slower)", value=False)
    st.divider()
    for persona, questions in EXAMPLES.items():
        st.caption(persona)
        for ex in questions:
            if st.button(ex):
                st.session_state["pending"] = ex
    st.divider()
    if st.button("Clear chat (start a new topic)"):
        st.session_state["history"] = []
        st.rerun()
    with st.expander("Data coverage and sources"):
        st.markdown(COVERAGE)
    with st.expander("Database schema"):
        st.code(agent.get_schema(), language="sql")
    st.caption(f"Model: {agent.MODEL} (local, Ollama) · Data: US flights 2025, 13 tables")

# ---------- main ----------
st.title("✈️ Flights Data Analyst")
st.caption("Ask a question about 2025 US flights in plain English. A small model (Qwen3-4B) runs on this "
           "computer, writes SQL, runs it, fixes its own errors and explains the result. No data leaves your machine.")
if not ready:
    st.error(f"Model `{agent.MODEL}` is not available. Start Ollama (`ollama serve`) and run `ollama pull {agent.MODEL}`.")
    st.stop()

if "history" not in st.session_state:
    st.session_state["history"] = []
for item in st.session_state["history"]:
    with st.chat_message("user"):
        st.write(item["question"])
    with st.chat_message("assistant"):
        show_result(item["result"])

question = st.chat_input("Ask a question, or a follow-up such as \"and for JFK?\"")
question = question or st.session_state.pop("pending", None)
if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner(f"Thinking ({mode})..."):
            res = agent.ask(question, mode, think, history=[{**h['result'], 'question': h['question']}
                                                       for h in st.session_state['history'] if h['result']['finished']])
        show_result(res)
    st.session_state["history"].append({"question": question, "result": res})
