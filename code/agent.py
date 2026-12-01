"""Text-to-SQL agent: question -> SQL -> run -> self-fix -> answer.

The model runs locally in Ollama. The loop has at most MAX_STEPS steps.
Tools: get_schema (schema text, built from the DB) and run_sql (read-only SQLite).
"""
import json, os, re, sqlite3, sys, time, urllib.request
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)  # so "python -I agent.py" can import knowledge.py and retrieval.py
DB = os.path.join(HERE, "data", "flights.db")
DB_URI = Path(DB).resolve().as_uri() + "?mode=ro"  # portable read-only SQLite address (works on Windows too)
OLLAMA = "http://localhost:11434/api/chat"
MODEL = os.environ.get("SQL_MODEL", "qwen3:4b")
MAX_STEPS = 5
SQL_TIMEOUT_S = 30  # one SQL query
TIME_BUDGET_S = 120  # whole question: after this the agent stops and says it ran out of time
MAX_ROWS = 50
MAX_HISTORY = 3  # earlier turns sent along for follow-up questions
LOG_ENABLED = os.environ.get("SQL_LOG", "1") != "0"  # set SQL_LOG=0 to switch off logging
LOG_PATH = os.path.join(HERE, "logs", "queries.jsonl")  # stays on this computer; one JSON line per question

ACTION_SCHEMA = {  # the runtime forces the model to answer in this JSON shape
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["run_sql", "answer"]},
        "sql": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": ["action"],
}

RULES = """You are a data analyst. You answer questions about a SQLite database of US flights in 2025.
Reply ONLY with JSON. Two actions:
{"action":"run_sql","sql":"<one SELECT statement>"}  -> I run it and show you the result or the error.
{"action":"answer","answer":"<short answer in plain English that uses the numbers from the result>"}
Rules:
- Use only tables and columns from the schema. Write SQLite SQL. One SELECT only.
- Cancelled flights have NULL delays. Use cancelled = 0 when you average delays.
- If a query gives an error or an empty result that looks wrong, fix the SQL and try again.
- If the database does not contain what is asked (for example an airline that is not in the airlines table), say so. Never answer with data about a different airline, airport or year.
- If the question asks for a breakdown the tables do not have (for example complaints by airport, when complaints exist only per airline), say that it is not available, and give the closest result you can, clearly labelled.
- If the question has several parts, answer every part.
- After you have the result, give the answer. Do not invent numbers."""


def get_schema(con=None):
    """Schema text for the prompt, built from the real database."""
    own = con is None
    con = con or sqlite3.connect(DB_URI, uri=True)
    lines = []
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    for t in tables:
        cols = ", ".join(f"{r[1]} {r[2]}" for r in con.execute(f"PRAGMA table_info({t})"))
        lines.append(f"TABLE {t}({cols})")
    if own:
        con.close()
    return "\n".join(lines)


def run_sql(sql, con):
    """Run one read-only SELECT. Returns (ok, text or error, rows)."""
    s = sql.strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", s) or ";" in s:
        return False, "Only a single SELECT statement is allowed.", None
    deadline = time.time() + SQL_TIMEOUT_S
    con.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 100000)
    try:
        cur = con.execute(s)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS)
        text = " | ".join(cols) + "\n" + "\n".join(" | ".join(map(str, r)) for r in rows)
        if not rows:
            text += "\n(no rows)"
        return True, text, rows
    except sqlite3.Error as e:
        return False, f"SQL error: {e}", None
    finally:
        con.set_progress_handler(None, 0)


_FROM_RE = re.compile(r"(?is)\b(?:from|join)\s+([a-z_]\w*)(?:\s+(?:as\s+)?([a-z_]\w*))?")
_NOT_ALIAS = {"where", "join", "left", "right", "inner", "outer", "cross", "on", "group", "order", "limit",
              "using", "union", "having", "natural", "select"}
_EQ_RE = re.compile(r"(?i)\b(?:([a-z_]\w*)\.)?([a-z_]\w*)\s*(?:=|like)\s*'([^']*)'")


def _tables_in(sql, con):
    """{alias or table name: table} for the real tables used in the query."""
    real = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    out = {}
    for t, a in _FROM_RE.findall(sql):
        if t in real:
            out[t] = t
            if a and a.lower() not in _NOT_ALIAS:
                out[a] = t
    return out


def columns_hint(sql, con):
    """Real columns of the tables the query uses (sent back after a 'no such column' error)."""
    lines = []
    for t in dict.fromkeys(_tables_in(sql, con).values()):
        cols = ", ".join(r[1] for r in con.execute(f"PRAGMA table_info({t})"))
        lines.append(f"{t}({cols})")
    return ("\nThe tables in your query have exactly these columns: " + "; ".join(lines) +
            ". Use only these. If you write f.column, declare the alias (FROM flights f).") if lines else ""


def value_hint(sql, con):
    """After an empty result: for each text filter col = 'x', show real values of that column."""
    amap = _tables_in(sql, con)
    msgs = []
    for q, col, val in _EQ_RE.findall(sql):
        table = amap.get(q) if q else None
        if not table:
            table = next((t for t in dict.fromkeys(amap.values())
                          if col in [r[1] for r in con.execute(f"PRAGMA table_info({t})")]), None)
        if not table:
            continue
        v = val.strip("%")
        try:
            deadline = time.time() + 5
            con.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 100000)
            like = [r[0] for r in con.execute(
                f"SELECT DISTINCT {col} FROM {table} WHERE {col} LIKE ? LIMIT 8", (f"%{v}%",))]
            vals = like or [r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM {table} LIMIT 15")]
        except sqlite3.Error:
            continue
        finally:
            con.set_progress_handler(None, 0)
        label = "Values containing it" if like else "Some real values"
        msgs.append(f"{table}.{col} has no value '{val}'. {label}: " + ", ".join(map(str, vals)) + ".")
        if col == "carrier" and not like:  # carrier holds codes: show which code is which airline
            names = ", ".join(f"{c}={n}" for c, n in con.execute("SELECT carrier, airline_name FROM airlines"))
            msgs.append("Carrier codes: " + names + ". Use the 2-letter code. These 14 are the ONLY airlines in the "
                        "database: if the airline in the question is not in this list, the data does not have it. "
                        "Say so in your answer. Never substitute a different airline.")
    return ("\n" + " ".join(msgs)) if msgs else ""


def chat(messages, think=False):
    body = json.dumps({"model": MODEL, "messages": messages, "stream": False, "think": think,
                       "format": ACTION_SCHEMA, "options": {"num_ctx": 8192, "temperature": 0}}).encode()
    req = urllib.request.Request(OLLAMA, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.load(r)
    return d["message"]["content"], d


def parse_action(text):
    text = re.sub(r"(?s)<think>.*?</think>", "", text)  # drop thinking text if any
    text = text.split("</think>")[-1].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else {"action": "answer", "answer": text}


def log_query(mode, think, res):
    """Append one line to logs/queries.jsonl (question, SQL, answer, timing). Never breaks the agent."""
    if not LOG_ENABLED:
        return
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": MODEL, "mode": mode, "think": think,
               "question": res["question"], "answer": res["answer"], "sql": res["sql"],
               "finished": res["finished"], "sql_runs": len(res["steps"]), "errors": res["errors"],
               "seconds": res["seconds"], "followup": res.get("followup", False)}
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def ask(question, mode="zero", think=False, history=None):
    """Run the agent on one question and log it. history: earlier turns (dicts with question, sql, answer)
    so that follow-up questions like 'and for JFK?' work."""
    res = _ask(question, mode, think, history)
    res["followup"] = bool(history)
    log_query(mode, think, res)
    return res


def _history_text(history):
    turns = [h for h in (history or []) if h.get("sql")][-MAX_HISTORY:]
    if not turns:
        return ""
    lines = [f"Q: {h['question']}\nSQL: {h['sql']}\nA: {h['answer']}" for h in turns]
    return "Conversation so far:\n" + "\n\n".join(lines) + "\n\nNew question (it may refer to the conversation above): "


def _ask(question, mode, think, history):
    """The agent loop. mode: zero | few | rag. Returns a dict with every step."""
    from retrieval import build_context
    prefix = _history_text(history)
    # a follow-up like "and for JFK?" has little meaning alone, so retrieval also sees the previous question
    retrieval_q = (history[-1]["question"] + " " + question) if prefix else question
    extra_context = build_context(mode, retrieval_q)
    t0 = time.time()
    con = sqlite3.connect(DB_URI, uri=True)
    system = RULES + "\n\nSCHEMA:\n" + get_schema(con) + (("\n\n" + extra_context) if extra_context else "")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prefix + question}]
    steps, last_rows, last_sql, last_cols, errors, seen = [], None, None, None, 0, set()
    for _ in range(MAX_STEPS):
        if time.time() - t0 > TIME_BUDGET_S:
            break
        raw, _meta = chat(messages, think)
        act = parse_action(raw)
        messages.append({"role": "assistant", "content": raw})
        if act.get("action") == "run_sql" and act.get("sql"):
            ok, text, rows = run_sql(act["sql"], con)
            steps.append({"sql": act["sql"], "ok": ok, "result": text})
            if ok:
                last_rows, last_sql = rows, act["sql"]
                last_cols = text.split("\n", 1)[0].split(" | ")  # column names (for the demo table)
            else:
                errors += 1
            key = re.sub(r"\s+", " ", act["sql"].strip().lower())
            hint = ""
            empty = ok and (not rows or (len(rows) == 1 and rows[0][0] in (0, None)))
            if key in seen:  # stuck-loop detection: same SQL again
                hint = ("\nYou already ran this exact query. Do not repeat it. Write a different query "
                        "that fixes the problem." + (value_hint(act["sql"], con) if empty else "")
                        + columns_hint(act["sql"], con))
            elif not ok and "no such" in text:
                hint = columns_hint(act["sql"], con)
            elif empty:
                hint = ("\nThe result is empty or zero, so a filter value or a join is probably wrong. "
                        "Fix the filter and run the corrected query." + value_hint(act["sql"], con))
            seen.add(key)
            messages.append({"role": "user", "content": ("RESULT:\n" if ok else "ERROR:\n") + text + hint})
        else:
            con.close()
            return {"question": question, "answer": act.get("answer", ""), "sql": last_sql,
                    "rows": last_rows, "columns": last_cols, "steps": steps, "errors": errors, "finished": True,
                    "seconds": round(time.time() - t0, 1)}
    con.close()
    return {"question": question, "answer": "(no answer: step limit reached)", "sql": last_sql,
            "rows": last_rows, "columns": last_cols, "steps": steps, "errors": errors, "finished": False,
            "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    import sys
    mode = os.environ.get("MODE", "zero")
    r = ask(" ".join(sys.argv[1:]) or "Which airline had the highest average arrival delay in 2025?", mode)
    for s in r["steps"]:
        print("SQL:", s["sql"], "\n ->", s["result"][:300].replace("\n", "\n    "))
    print("ANSWER:", r["answer"], f"({r['seconds']}s, {r['errors']} errors)")
