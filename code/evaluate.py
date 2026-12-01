"""Evaluate the text-to-SQL agent on eval_questions.json.

Usage: python3 evaluate.py [modes] [--think] [--model NAME] [--limit N]
       python3 evaluate.py zero few rag
Results go to results/<tag>.jsonl (one line per question; finished questions are skipped on re-run).
Metrics per mode and level:
  execution rate     final SQL ran without error and the agent gave an answer
  execution accuracy the result of the final SQL matches the gold SQL result (see same_result)
  steps, self-fix errors, seconds per question
"""
import json, os, sqlite3, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import agent
agent.LOG_ENABLED = False  # evaluation runs are not logged

RES = os.path.join(HERE, "results")
GOLD_CACHE = os.path.join(RES, "gold_cache.json")


def norm(v):
    if isinstance(v, (int, float)):
        return round(float(v), 1)  # 1 decimal: tolerant to rounding differences in averages
    return str(v).strip().lower() if v is not None else None


def same_result(model_rows, gold_rows):
    """Same number of rows, and every gold row's values all appear in a model row (extra columns allowed).
    Row order is ignored unless the gold has one row. Floats are compared to 1 decimal."""
    if model_rows is None or len(model_rows) != len(gold_rows):
        return False
    m = [[norm(x) for x in r] for r in model_rows]
    used = set()
    for g in gold_rows:
        gv = [norm(x) for x in g]
        for i, row in enumerate(m):
            if i not in used and all(x in row for x in gv):
                used.add(i)
                break
        else:
            return False
    return True


def gold_rows(qs):
    os.makedirs(RES, exist_ok=True)
    cache = json.load(open(GOLD_CACHE)) if os.path.exists(GOLD_CACHE) else {}
    con = sqlite3.connect(agent.DB_URI, uri=True)
    for q in qs:
        if str(q["id"]) not in cache or cache[str(q["id"])]["gold"] != q["gold"]:
            cache[str(q["id"])] = {"gold": q["gold"], "rows": [list(r) for r in con.execute(q["gold"]).fetchall()]}
    json.dump(cache, open(GOLD_CACHE, "w"))
    return {int(k): v["rows"] for k, v in cache.items()}


def run(mode, think, qs, gold, tag):
    path = os.path.join(RES, tag + ".jsonl")
    done = {json.loads(l)["id"] for l in open(path)} if os.path.exists(path) else set()
    with open(path, "a") as out:
        for q in qs:
            if q["id"] in done:
                continue
            r = agent.ask(q["q"], mode, think)
            rec = {"id": q["id"], "level": q["level"], "mode": mode, "think": think, "model": agent.MODEL,
                   "question": q["q"], "answer": r["answer"], "sql": r["sql"], "finished": r["finished"],
                   "n_sql_runs": len(r["steps"]), "errors": r["errors"], "seconds": r["seconds"],
                   "exec_ok": bool(r["finished"] and r["rows"] is not None),
                   "correct": bool(r["finished"] and same_result(r["rows"], gold[q["id"]]))}
            out.write(json.dumps(rec) + "\n"); out.flush()
            print(f"[{tag}] q{q['id']:>2} L{q['level']} {'OK ' if rec['correct'] else 'BAD'} {r['seconds']:>5}s  {q['q'][:60]}", flush=True)


def summary(tag):
    path = os.path.join(RES, tag + ".jsonl")
    rows = [json.loads(l) for l in open(path)]
    print(f"\n== {tag}: {len(rows)} questions")
    for lvl in (None, 1, 2, 3):
        rs = [r for r in rows if lvl is None or r["level"] == lvl]
        if not rs:
            continue
        n = len(rs)
        print(f"  {'all' if lvl is None else 'L' + str(lvl):>3}  n={n:<3} exec_rate={sum(r['exec_ok'] for r in rs)/n:5.1%}  "
              f"accuracy={sum(r['correct'] for r in rs)/n:5.1%}  sql_runs={sum(r['n_sql_runs'] for r in rs)/n:.1f}  "
              f"errors={sum(r['errors'] for r in rs)/n:.2f}  sec={sum(r['seconds'] for r in rs)/n:.1f}")


if __name__ == "__main__":
    args = sys.argv[1:]
    think = "--think" in args
    if "--model" in args:
        agent.MODEL = args[args.index("--model") + 1]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    skip = {args[args.index(f) + 1] for f in ("--model", "--limit") if f in args}
    modes = [a for a in args if not a.startswith("--") and a not in skip] or ["zero", "few", "rag"]
    qs = json.load(open(os.path.join(HERE, "eval_questions.json")))[:limit]
    gold = gold_rows(qs)
    for mode in modes:
        tag = f"{agent.MODEL.replace(':', '-')}_{mode}" + ("_think" if think else "")
        run(mode, think, qs, gold, tag)
        summary(tag)
