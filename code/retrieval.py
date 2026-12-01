"""Retrieval (RAG) over column notes and example queries, using Ollama embeddings."""
import json, math, os, urllib.request
from knowledge import DOCS, EXAMPLES, FEWSHOT_IDX

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "data", "embeddings.json")
EMBED_MODEL = "nomic-embed-text"
_index = None


def embed(texts):
    body = json.dumps({"model": EMBED_MODEL, "input": texts}).encode()
    req = urllib.request.Request("http://localhost:11434/api/embed", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["embeddings"]


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def _load():
    global _index
    if _index:
        return _index
    items = [("doc", d) for d in DOCS] + [("ex", q) for q, _ in EXAMPLES]
    key = json.dumps([t for _, t in items])
    if os.path.exists(CACHE):
        c = json.load(open(CACHE))
        if c.get("key") == key:
            _index = c
            return _index
    vecs = embed(["search_document: " + t for _, t in items])
    _index = {"key": key, "vecs": vecs}
    json.dump(_index, open(CACHE, "w"))
    return _index


def retrieve(question, k_docs=4, k_ex=3):
    idx = _load()
    qv = embed(["search_query: " + question])[0]
    scored = [(_cos(qv, v), i) for i, v in enumerate(idx["vecs"])]
    nd = len(DOCS)
    docs = sorted([s for s in scored if s[1] < nd], reverse=True)[:k_docs]
    exs = sorted([s for s in scored if s[1] >= nd], reverse=True)[:k_ex]
    return [DOCS[i] for _, i in docs], [EXAMPLES[i - nd] for _, i in exs]


def _fmt_examples(exs):
    return "\n".join(f"Q: {q}\nSQL: {s}" for q, s in exs)


def build_context(mode, question):
    """Extra prompt text for each adaptation mode: zero, few, rag."""
    if mode == "zero":
        return ""
    if mode == "few":
        return "EXAMPLES:\n" + _fmt_examples([EXAMPLES[i] for i in FEWSHOT_IDX])
    if mode == "rag":
        docs, exs = retrieve(question)
        return ("NOTES ABOUT THE DATA:\n- " + "\n- ".join(docs) +
                "\n\nSIMILAR EXAMPLES:\n" + _fmt_examples(exs))
    raise ValueError(mode)
