# Concepts behind the Flights Data Analyst

This file is for you (Neeraj) to learn from. It is not part of the submission.
For each part of the app it answers two questions: **what is it?** and **why do we do it?**
Claude updates this file as the project changes. See the update log at the end.

Writing style: short sentences, simple words (ASD-STE100 style), because you read this to learn.

---

## 1. The big idea

**What the app does.** You type a question in English, for example "Which airline had the most mishandled bags?".
The app finds the answer in a database of US flights from 2025. It shows the answer, the SQL it used, and a table.

**The problem we solve.** Most people cannot write SQL. Data analysts spend time on simple questions.
A tool that turns English into SQL lets anyone ask questions of their own data.

**Why this is a good course project.** The course is about generative AI. This project uses a language model
in a way that is useful, measurable and runs on a laptop. It also has all the parts of a real product:
data, model, agent, evaluation, interface.

**The pipeline in one line:**

```
question -> (model writes SQL) -> (database runs SQL) -> (result goes back to model) -> answer
```

---

## 2. Why the model runs locally

> **Code:** `agent.py` constants `OLLAMA` (address `localhost:11434`) and `MODEL` (`"qwen3:4b"`, changeable with the `SQL_MODEL` variable) ·
> `agent.py` `chat()` sends one request to Ollama · `README.md` step 2 (`ollama pull`) · `retrieval.py` constant `EMBED_MODEL` (`"nomic-embed-text"`)

**What "local" means.** The model runs on your own computer. No question and no data goes to the internet.
We use **Ollama** (an *inference engine*: a program that loads a model and runs it) and the model **Qwen3-4B**.
"Inference" means using a trained model to make an answer. "Training" means building the model. We only do inference.
The model file is like a music file. Ollama is like the music player. Ollama is built on **llama.cpp**, another well-known inference engine.

**Why local?**
1. **Privacy.** Real companies do not want to send their data to an outside service.
2. **Cost.** A local model has no price per question.
3. **Course rule.** The project asks for a local setup.
4. **Control.** We choose the exact model version. The answers do not change when a vendor updates a model.

**Why Qwen3-4B?**
- "4B" means 4 billion parameters. This is small. It fits in 2.9 GB of memory and runs at about 67 tokens per second on your Mac.
- It is good at writing code for its size, and it can follow a strict output format.
- A bigger model would write better SQL. It would also be slow or would not fit on a laptop. A small model is the hard case,
  and that is what makes the project interesting: *how far can we push a small model without training it?*

**What "quantization" means.** A model is a very large list of numbers (called *weights*). Qwen3-4B has 4.0 billion of them.
Normally each weight uses 16 bits. That is 4.0 billion x 2 bytes = **8 GB**. Quantization stores each weight with fewer bits.
Fewer bits means a smaller file and faster reading from memory. The cost is a small loss of precision.

**How we know the size is right.** The file we downloaded is 2.5 GB. 2.5 GB x 8 bits / 4.0 billion weights = about **5 bits per weight**
(a little above 4, for reasons below). 8 GB down to 2.5 GB is about 3 times smaller.

**What "Q4_K_M" means.** The name is a code from llama.cpp (the engine under Ollama):
- **Q4** = about 4 bits for most weights. A 4-bit number has only 16 possible values (0 to 15).
- **K** = the "K-quant" method. The weights are cut into small *blocks* (32 weights each, grouped in bigger blocks of 256).
  Each block keeps its own **scale** (and offset). A weight is stored as a small whole number `q`, and it is rebuilt as
  `weight = scale x q + offset`. Because every block has its own scale, a block of small numbers and a block of large numbers
  are both stored well. This is why K-quants lose less quality than plain 4-bit rounding.
- **M** = "medium". It is a quality setting. K-quants come in S (small), M (medium) and L (large). In M, the most sensitive
  weights (parts of the attention and feed-forward layers) are kept at a higher precision (6 bits), and the rest at 4 bits.
  This is why the average is about 5 bits and not exactly 4.

**Who did the quantization?** Not us. The model makers trained the model in 16 bits. A tool from llama.cpp
(`llama-quantize`) converted it to Q4_K_M. Ollama's library stores that finished file, and `ollama pull qwen3:4b` downloads it.
We did not change it.

**Why Q4_K_M?** It is the usual choice for laptops: about 3 times smaller than 16 bits, and the quality is close to the original.
Lower (Q2, Q3) saves more memory but the answers get clearly worse. Higher (Q6, Q8) is better but larger.
You can see the setting yourself with `ollama show qwen3:4b` (the line "quantization Q4_K_M").

**Why this matters for our project.** The 4-bit model is a small cost in accuracy. It could be one reason the model makes mistakes
that a larger or 16-bit model would not. We did not test a 16-bit version, so we cannot say how much it costs.

**What a "token" is.** A piece of text, about 3 to 4 letters. Models read and write tokens. "67 tokens per second"
is the writing speed.

---

## 3. Why SQL, and not "ask the model about the data"

> **Code:** `agent.py` `get_schema()` builds the schema text from the real database · `agent.py` `run_sql()` runs the query and returns
> the result or the error · `agent.py` `run_sql()` with `MAX_ROWS` (the model sees at most 50 rows)

**Option A: give the data to the model.** The database has 7 million flight rows.
One row is about 50 tokens, so the table is about **350 million tokens**.
The model can read at most **262,144 tokens** at once (its *context window*; Qwen3-4B reports this in `ollama show qwen3:4b`).
That is about 1,300 times too small. So the model cannot read the data, even with its full window.
(In our code we use only 8,192 tokens of it. See the `num_ctx` row in section 5.)

**Option B: the model writes SQL and the database does the work.** This is what we do.

**Why B is better:**
1. **Exact numbers.** A database counts exactly. A language model guesses numbers and can make arithmetic errors.
2. **It scales.** The same method works for 7 thousand rows or 7 billion rows.
3. **You can check it.** The SQL is visible. A person can read it and see if it is right.
4. **Safe.** The model never sees private rows. It sees only the result of a query.

**The cost of B.** The model must write correct SQL. This is the hard part, and most of the project is about it.

---

## 4. The database

> **Code:** `build_db.py` builds `flights`, `airports`, `aircraft_models`, `aircraft`, `airlines`,
> `cancellation_codes` and the **indexes** (one per frequently used column) · `extend_db.py` builds `fares`,
> `airline_finance`, `route_traffic`, `baggage`, `airline_fuel`, `holidays`, `complaints` ·
> `parse_complaints.py` reads the DOT PDFs · `dl_bts.sh` downloads the flight files · the traps are written in `knowledge.py` (`DOCS`)

### Why SQLite
SQLite is one file (`flights.db`). It needs no server and no setup. Python has it built in.
This makes the project easy to install and to submit. A company would use PostgreSQL or similar. The SQL is almost the same.

### What is in it (13 tables, 1.5 GB)
- **flights** (7 million rows): one row per flight. This is the *fact table* (the big table of events).
- **airlines, airports, aircraft, aircraft_models, cancellation_codes**: *dimension tables* (small tables that describe things).
- **route_traffic, fares, airline_finance, baggage, airline_fuel, holidays, complaints**: extra tables. We added them so the
  agent must work across many tables, as in a real company.

### Why many tables? (JOIN)
Each fact is stored once. The flights table stores `carrier = 'UA'`. It does not store "United Air Lines" 700,000 times.
The name lives in the airlines table. To get the name you **JOIN** the two tables on `carrier`.
Joins are the hardest part of SQL for a small model. This is why joins are the weak point in our results.

### Why indexes
An *index* is like the index of a book. Without it, the database reads all 7 million rows to find one airport.
With it, the answer comes in milliseconds. We built indexes on the columns that questions use most (carrier, origin, dest, date).

### Where the data comes from
All public. BTS (flights, traffic), FAA (aircraft), OurAirports, DOT (fares, finance, baggage, fuel, complaints).
It is only aggregates and public records, so there are no privacy problems.

### Why 2025 and not 2024
We first planned 2024. We switched to 2025 because it is newer data. We checked on 2026-11-27 what each year offers:
- **2025:** flights Jan to Dec. Fares Q1 and Q2 only (BTS has not published Q3 and Q4; the files return 404). Complaints Jan to Jul only.
- **2024:** a real check on 2026-11-27 found: flights complete (12 zips on disk, 7,079,061 rows, no corrupt file, 15 carriers: one more than ours, `9E` Endeavor Air);
  fares: all four DB1B quarters are published (the server answers 200; we did not download them); finance: all four quarters in the DOT API;
  T-100, baggage and fuel: very likely complete (long history in TranStats), not tested because they need the manual download form;
  **complaints: not verified, and risky.** DOT published 2024 submissions in separate "Consumer Submission Data" PDFs after a delayed release,
  and the format may differ from the 2025 reports our parser reads. DOT's site blocks scripted downloads (403), so only a person with a browser can check.

**So 2024 would give complete data.** We stayed with 2025 for one reason: **time**. A switch means a new database build,
new downloads (fares, T-100, baggage, fuel, 12 complaint PDFs), new holidays (leap year), a re-check of all 52 gold queries,
a new evaluation run and new numbers in every document. We estimated 4 to 6 hours of work, with 3 days left before the deadline
and the slides, demo and Windows test still open.
The FAA registry snapshot is a small extra point: it is from today, so it fits 2025 slightly better than 2024.
The incomplete coverage is not hidden. The app shows it (coverage panel) and the README lists it.

### The "traps" in the data
A trap is a fact that makes a correct-looking query give a wrong answer. We found these by testing:
- FAA tail numbers have no "N" prefix, but flights do. A join gives zero rows until you fix it.
- `AIRBUS` and `AIRBUS INDUSTRIE` are two names for one maker.
- FAA seat counts are the *certified maximum*, not the real seats.
- Baggage has two rows per month for four airlines. You must add them.
- `airports.name` is a full name, not a code.
- `airline_finance` has no year column, and `carrier` is a code.

**Why we write the traps down.** The model cannot know them. We put them in "column notes" (section 6).
This is the main way to help a small model.

---

## 5. The agent loop

> **Code map for this section** (`agent.py`):
>
> | Idea | Where |
> |---|---|
> | The loop itself | `_ask()` (the `for` loop over `MAX_STEPS`) |
> | Public entry point (adds logging and history) | `ask()` |
> | Rules text for the model | `RULES` |
> | Forced JSON shape | `ACTION_SCHEMA`, used as `"format"` in `chat()` |
> | Temperature 0 and `num_ctx` 8192 | `chat()` |
> | Step, time and row limits | `MAX_STEPS`, `SQL_TIMEOUT_S`, `TIME_BUDGET_S`, `MAX_ROWS`; the time budget is checked inside the loop |
> | Read-only database | `DB_URI` (`?mode=ro`) |
> | SELECT-only guard | `run_sql()` (regex, and `;` is refused) |
> | 30 s limit per query | `run_sql()` (`set_progress_handler`) |
> | Thinking tags removed, JSON parsed | `parse_action()` |
> | Thinking mode switch | the `think` argument of `chat()` and `ask()`; the checkbox in `app.py` |

**What an "agent" is.** A program that lets a model act, see the result, and act again.
Our agent has two actions: **run a query** or **give the final answer**.

```
1. Give the model: rules + database schema + (helpful notes) + your question
2. Model replies with JSON: {"action":"run_sql","sql":"SELECT ..."}
3. We run the SQL. We send back the result, or the error.
4. Model reads the result. It runs another query, or it answers.
5. Stop after 5 steps, or after 120 seconds.
```

### Why each design choice

| Choice | Why |
|---|---|
| **Schema in the prompt** | The model must know the table and column names. It cannot guess them. |
| **Forced JSON output** | A small model drifts from the format. We tell Ollama the exact shape (`format`), and it cannot break it. |
| **Self-fix loop** | The first SQL is often wrong. If the error goes back to the model, it can fix the mistake. This is what makes it an *agent*. |
| **Max 5 steps, 120 s** | Without a limit, the model can loop forever. A product must always stop. |
| **Temperature 0** | Temperature is randomness. At 0 the model picks the most likely token every time. SQL needs to be stable, not creative. |
| **num_ctx 8192** | *Our* setting, not the model's limit. The model can take up to 262,144 tokens. The memory for the conversation (the *KV cache*) grows with this number, so a larger value uses more RAM and is slower. We measured the starting prompt: about 790 tokens (zero-shot), 970 (few-shot) and 1,180 (RAG). Query results add more at each step (up to 50 rows each), so 8,192 leaves enough room for 5 steps. |
| **Read-only database** | The model must not be able to damage data. The file opens with `mode=ro`. |
| **SELECT only, one statement** | A second safety layer. We refuse DROP, DELETE, ATTACH, PRAGMA and `;` tricks. Tests check this. |
| **30 s limit per query** | One bad query (a join of two huge tables) must not freeze the app. |
| **Rows cap (50)** | A huge result would fill the model's memory. |
| **Thinking tags removed** | Qwen3 can "think" in text first. We strip it so JSON parsing works. |

### Thinking mode
Qwen3 can think step by step before it answers. We measured it: about 3 points better on 35 questions,
but 90 times slower (307 s against 3.5 s). So it is off by default. This is a good trade-off to explain on a slide.

---

## 6. Adaptation without training

> **Code:** `knowledge.py` `DOCS` (20 column notes) · `knowledge.py` `EXAMPLES` (19 question and SQL pairs) ·
> `knowledge.py` `FEWSHOT_IDX` (the 4 fixed few-shot examples) · `retrieval.py` `build_context(mode, question)` builds the extra prompt text
> for zero, few or rag · `retrieval.py` `embed()` calls `nomic-embed-text` · `retrieval.py` `_cos()` is the cosine similarity ·
> `retrieval.py` `_load()` embeds everything once and caches it in `data/embeddings.json` · `retrieval.py` `retrieve()` picks the
> top 4 notes and top 3 examples (`k_docs=4`, `k_ex=3`)

**What "adaptation" means.** The model knows SQL in general. It does not know *our* database.
We must adapt it. The normal way is *fine-tuning* (training the model more). That needs a GPU and a lot of time.
We adapt it only by changing the **prompt**. This is cheaper, faster and easy to change.

We compare three methods. The model, database and agent loop are the same in all three.

| Method | What the model sees | Idea |
|---|---|---|
| **Zero-shot** | Schema + question | The model uses only what it already knows. |
| **Few-shot** | + 4 fixed example questions with SQL | "Show, don't tell". The model copies the style. |
| **RAG** | + the 4 most relevant notes and 3 most similar examples | The right help at the right time. |

### How RAG works
**RAG = Retrieval-Augmented Generation.**
1. We write **notes** (20) about the data and **examples** (19) of question + correct SQL.
2. An *embedding model* (`nomic-embed-text`) turns each text into a list of numbers (a *vector*).
   Texts with a similar meaning get vectors that point the same way.
3. When you ask a question, we turn it into a vector too.
4. We compute **cosine similarity** between it and every note and example. We pick the closest ones.
5. We paste them into the prompt.

**Why RAG wins.** Few-shot gives the same 4 examples to every question. Most are not relevant.
RAG gives the notes that matter for *this* question. Ask about Boeing aircraft and you get the note about the FAA "N" prefix.
This is why RAG's join accuracy is 89.5% and zero-shot's is 31.6%.

**Why not put everything in the prompt?** The model could take 262,144 tokens, but a long prompt is slower and confuses a small model.
All 20 notes and 19 examples together are much longer than the 7 we pick. Short and relevant works better than long and complete.

---

## 7. Feedback to the model (hints)

> **Code:** `agent.py` `_ask()` chooses the hint: `empty` result, repeated SQL (`if key in seen`), or "no such" error ·
> `agent.py` `columns_hint()` · `agent.py` `value_hint()` (also adds the airline code list) · `agent.py` `_tables_in()` finds the tables
> and aliases in a query · `agent.py` `RULES` holds the "never substitute" rules · tests: `test_agent.py` class `Hints`

A small model often repeats a mistake. We found that the *error message* is the most important thing we send back.
A message like "no such column: year" does not help. The model has no new fact to use. So we made the feedback richer:

| Situation | What we send back | Why |
|---|---|---|
| "no such column" error | The real columns of the tables in the query. Also: "declare your alias". | The model sees the right names. |
| Query returns 0 rows on a text filter | The real values of that column (or similar ones). | `carrier = 'Spirit'` -> "the codes are DL, NK, UA ... NK = Spirit". |
| Same SQL twice | "Do not repeat it" + the facts above. | Stops loops. |

**An important lesson.** Our first hint said "explore with SELECT DISTINCT". The model then wrote huge, broken queries and looped.
*A vague hint can cause the failure it tries to prevent.* Concrete facts work. Vague advice does not.

**Another lesson.** After we added the airline code list, the model answered "Air India" with United's numbers.
It chose a code from the list. So we added: "these are the ONLY airlines; if it is not here, say so; never substitute".
*Each fix can create a new failure. You must test after every change.*

**What we could not fix.** For "which airport has the most complaints?" the agent answers with an airline,
and does not say that complaints have no airport. The model does not check that its answer matches the question.
This is a real limit of small models. We keep it as an honest example for the limitations slide.

---

## 8. Evaluation: how we know it works

> **Code:** `eval_questions.json` (52 questions with gold SQL and level) · `evaluate.py` `same_result()` (the scoring rule) ·
> `evaluate.py` `norm()` (rounding to 1 decimal, lower case) · `evaluate.py` `gold_rows()` runs the gold SQL once and caches it in
> `results/gold_cache.json` · `evaluate.py` `run()` asks every question, and can be stopped and resumed · `evaluate.py` `summary()` prints
> the table per level · results: `results/qwen3-4b_zero.jsonl`, `_few.jsonl`, `_rag.jsonl` · tests: `test_agent.py` class `Scoring`

**Why evaluate (the purpose of the evaluation flow).** The flow answers one question: *how often is the agent right, and which adaptation method is best?* Without numbers, "it seems to work" is only an opinion.
- **A demo shows a few lucky questions.** You choose examples that work. The evaluation sends the same 52 questions through every method, so the comparison is fair.
- **It is how we chose the method.** Zero-shot 63.5%, few-shot 73.1% and RAG 84.6% are the reason the demo defaults to RAG. Without it, the choice would be a guess.
- **It shows whether a change helped.** After each hint or note fix we ran it again. RAG went from 78.8% to 84.6%. It would also show if a fix broke something else.
- **It finds the weak spots.** It showed that joins were the problem (31.6% in zero-shot, 89.5% with RAG). The failures (q21, q46 and others) are the limitations on slide 11.
- **The course asks for it.** The grade wants evaluation results, "several representative example outputs" and a discussion of strengths and weaknesses.
- **What it is not.** It is not part of the app. A user never sees it, and it does not run while someone chats. It also cannot say whether one new live answer is right; it only measures the 52 known questions. That gap is the verification topic in F6.
- **One sentence for the talk:** "We tested the agent on 52 questions with known correct answers, in three modes, so we could pick the best method and report honest numbers, including where it fails."
- The flow (picture E in section 14) is only the mechanism: ask, run the gold SQL, compare the rows, count right and wrong. The purpose is the results table.

### The test set
52 questions that we wrote, each with a **gold SQL** (a correct query that we checked by hand).
Three levels:
- **L1 (16):** one table. Example: "How many flights are in the database?"
- **L2 (17):** filters and groups. Example: "Which origin airports have the highest average fare?"
- **L3 (19):** joins across tables. Example: "How many Boeing flights left JFK?"

### The metrics
- **Execution rate:** the SQL ran without error and the agent gave an answer.
- **Execution accuracy:** the result of the model's SQL matches the result of the gold SQL.
  This is the standard measure for text-to-SQL. It does not compare the SQL text, because two different queries can give the same answer.
- Rules: extra columns are allowed; numbers compare to 1 decimal; row order is ignored.

### Honest limits of our evaluation (say these in the Q&A)
1. **Small test set.** With 52 questions, one question is 1.9 points. A difference of 1 or 2 questions is noise.
2. **Run-to-run variation.** Even at temperature 0, results moved 2 to 4 points between runs (GPU arithmetic is not perfectly repeatable).
3. **We tuned on the test set.** We read the failures and improved the hints and notes. So the final numbers are somewhat optimistic.
   The fix is a fresh **held-out set** we have not looked at. This is a possible next step.
4. **Scoring artifacts.** Some "wrong" answers are right in meaning (q48 gives billions in text but raw dollars in the SQL).
5. **No test for unanswerable questions.** Air India and complaints-by-airport show this matters.

### What the results say
| Method | Accuracy | Joins |
|---|---|---|
| Zero-shot | 63.5% | 31.6% |
| Few-shot | 73.1% | 52.6% |
| RAG | 84.6% | 89.5% |

The order was the same in every run. The first version (before the hint fixes) was 57.7%, 67.3% and 78.8%.
*Most of the gain from zero-shot to RAG comes from joins*, because notes tell the model the traps.

### Data leakage
If a test question also appears in the examples, RAG would just copy the answer. That is cheating.
We checked that no evaluation question is in the example list.

---

## 9. Making it a product, not only a demo

> **Code:** logging `agent.py` `log_query()` (file `logs/queries.jsonl`, switch `SQL_LOG=0`) · follow-ups `agent.py`
> `_history_text()`, and `app.py` passes `history=` · "Clear chat" `app.py` · coverage panel `app.py` `COVERAGE` ·
> tests `test_agent.py` (run `python -m unittest -v test_agent`) · pinned versions `requirements.txt` · time limits `SQL_TIMEOUT_S` and `TIME_BUDGET_S` in `agent.py` ·
> portable database path `DB_URI` in `agent.py` · zip rules `make_zip.sh` (excludes raw data, logs and `.venv`)

| Part | What we did | Why |
|---|---|---|
| **Logging** | Each question goes to `logs/queries.jsonl` (question, SQL, answer, time, errors). Local only. | A real product learns from its failures. This is how you find the next fix. The evaluation does not write to it. |
| **Unit tests** (31) | SQL guard, parser, hints, scoring, history, logging, time limits. Run in under a second. | A change must not silently break the safety guard or the scoring. |
| **Live tests** (3) | Simple count, unknown airline, follow-up. Need Ollama. | Checks the whole path, end to end. |
| **Pinned versions** | `streamlit==1.67.0`, `pandas==3.1.1`; Python 3.12 and 3.15; Ollama 0.40.18; model digests. | "Works on my machine" must work on the grader's machine. A new library version can break the app. |
| **Follow-up questions** | The agent sees the last 3 answers. Retrieval also sees the previous question. | Chat users say "and for JFK?". Without history that fails. |
| **Data coverage panel** | The app shows which months each table covers and its source. | Users must know the limits (fares Q1 and Q2 only). This is data governance. |
| **Time budget** | 120 s per question, 30 s per query. | A product must always answer or stop. |
| **Portable database path** | `Path.as_uri()` | A Windows path like `C:\...` breaks a SQLite URI. Karuna uses Windows. |

**Governance in short:** know where data comes from, know what it covers, say so to the user, and keep private data out.

---

## 10. Incident log: what went wrong and what it taught us

| What happened | Cause | Lesson |
|---|---|---|
| JFK Boeing question: 0 rows, then a loop | Wrong column (`o.name = 'JFK'`); a vague hint; alias bug | Give concrete facts in feedback. Notes must name the traps. |
| United revenue: "no such column: year" five times | Table has no year column; error gave no help | An error message must carry new information. |
| Spirit: 0 rows | `carrier` holds codes, not names | Show real values when a filter finds nothing. |
| Air India answered with United's data | The code list invited a substitution | A new hint can cause a new failure. Add "never substitute". |
| Complaints "by airport" answered by airline | The model does not check that the answer fits the question | Small models need a check step. This is a known limit. |
| One question took 5 minutes | A join of two huge tables hit the 60 s limit 5 times | Always have a total time budget. |
| Zip grew to 456 MB | Your `.venv` was inside `code/` | Always check what the zip contains. We now exclude `.venv`. |
| Streamlit listened on all network interfaces | Default setting; `streamlit run` prints a Network URL | Check what a program listens on (`lsof -iTCP -sTCP:LISTEN`). We set `address = "localhost"`. |
| A test run took 460 s for one trivial question | The laptop slept or Ollama stalled | Re-run strange timings before you report them. |
| zero/few results moved 2 to 4 points between runs | GPU arithmetic is not perfectly repeatable | Report ranges; do not trust small differences. |

---

## 11. Glossary

- **Agent:** a program where a model acts, sees the result, and decides the next step.
- **Context window:** how many tokens the model can read and write in one conversation. Qwen3-4B supports up to 262,144. We choose to use 8,192 (`num_ctx`) to save memory and time.
- **KV cache:** the memory the model uses to remember the conversation so far. It grows with the number of tokens.
- **Q4_K_M:** a way to store model numbers in about 4.5 to 5 bits each. See section 2.
- **Cosine similarity:** a number that says how close the meaning of two texts is (via their vectors).
- **Embedding:** a text turned into a vector of numbers that captures its meaning.
- **Execution accuracy:** the model's SQL gives the same result as the gold SQL.
- **Few-shot:** the prompt has a few examples.
- **Fine-tuning:** training a model more on your own data. We do not do it.
- **Gold SQL:** the correct query we wrote for a test question.
- **Index:** a database structure that makes lookups fast.
- **JOIN:** combine two tables on a shared column.
- **Leakage:** test answers appear in the examples, so the test is not fair.
- **Inference:** using a trained model to produce an answer (not training it).
- **Inference engine (model runtime, model server):** a program that loads a model and runs it. Examples: Ollama, llama.cpp, LM Studio, vLLM.
- **Ollama:** an inference engine with an easy layer on top. It downloads models, runs them, and gives a local web address (`localhost:11434`) that our code calls.
- **Quantization:** store model numbers with fewer bits to save memory.
- **RAG:** find relevant notes and examples first, and add them to the prompt.
- **Temperature:** randomness of the model. 0 = always the most likely token.
- **Token:** a piece of text (about 3 to 4 letters).
- **Zero-shot:** the prompt has only the task and the schema.

---

## 12. Questions you may get in the Q&A (short answers)

> Each answer points to the code that proves it. Use these when someone asks "show me".

1. **Why a small local model?** Privacy, no cost, and it is the harder case. We wanted to see how far prompting can go.
2. **Why not fine-tune?** It needs training data, a GPU and time. Prompt changes were enough to go from 63% to 85%, and they are easy to change.
3. **Why does RAG help joins so much?** The notes name the traps (such as the "N" prefix) and the examples show a join that fits the question. *(Show: `knowledge.py` `DOCS[7]`, and `retrieval.py` `build_context`.)*
4. **How do you know the answers are right?** The SQL is shown, and we measure execution accuracy on 52 questions with checked gold SQL. *(Show: `evaluate.py` `same_result`, `eval_questions.json`.)*
5. **What is the main weakness?** The model does not notice when the data cannot answer the question (Air India, complaints by airport).
6. **Is the evaluation fair?** Mostly, but we tuned on the same 52 questions, so the numbers are a little high. A held-out set is the next step.
7. **Could it damage the database?** No. The file opens read-only, only one SELECT is allowed, and tests check the guard. *(Show: `DB_URI` and `run_sql()` in `agent.py`; `test_agent.py` class `RunSqlGuard`.)*
8. **Why is thinking mode off?** 3 points better but 90 times slower.
9. **What would you do next?** A held-out test set with unanswerable questions, a self-check step, a second model for comparison.

---

## 13. System design: how the pieces fit

Read this section after sections 5 and 9. It answers seven design questions, then lists the design topics that are easy to miss.

### The picture

![Components: what runs where](diagrams/a_components.png)

There are **two programs** running on your computer: (1) the Ollama server, and (2) the Streamlit process. The agent is not a separate server.
It is a Python module that the Streamlit process imports. The database is a file that the same process opens. That is the whole system.

### What happens for one question (the full path)

1. You type a question in the browser. Streamlit sends it to the Python process.
2. `app.py` calls `agent.ask(question, mode, think, history)`.
3. `retrieval.py` finds the closest notes and examples (RAG only). It calls Ollama's embedding model for this.
4. `agent.py` builds one big **system prompt**: the rules, the schema, the notes and examples. The user message is your question (plus earlier answers for a follow-up).
5. `agent.py` sends the messages to Ollama (`/api/chat`). The model replies with JSON.
6. If the JSON says `run_sql`, `run_sql()` checks it, runs it on the database, and turns the result (or error) into text.
7. That text goes back to the model as the next message, with a hint if needed. Go to step 5.
8. If the JSON says `answer`, the loop ends.
9. `ask()` writes one log line and returns a dictionary (answer, SQL, rows, columns, steps, errors, seconds).
10. `app.py` shows the answer, the SQL, the table, a chart if the result fits, and the metrics.

A typical question takes 2 to 5 seconds: about 1 second for each model call and a few milliseconds for the database.

---

### Q1. How is the text converted to SQL?

**The language model does it. We do not have a rule-based translator.** No code of ours understands English.

- The model learned SQL during training, from a large amount of code and text. It does not know *our* database.
- Everything it knows about our database comes from the prompt: the table and column names (`get_schema()`), the notes, and the examples.
- The model writes the SQL **one token at a time**. At each step it picks the most likely next token (temperature 0). The forced JSON shape makes sure the output is `{"action":"run_sql","sql":"..."}`.
- Our code only does one thing with the result: it cuts the `sql` string out of the JSON (`parse_action()`).

Example. The prompt contains `TABLE flights(... origin TEXT, dest TEXT ...)`. You ask "How many flights went from LAX to SFO?".
The model has seen millions of patterns like "count rows where column = value". It writes
`SELECT COUNT(*) FROM flights WHERE origin = 'LAX' AND dest = 'SFO'`.

This is why the quality depends so much on the prompt (section 6), and why a wrong note or a missing note causes a wrong query.

> **Code:** `agent.py` `_ask()` (builds the system prompt), `get_schema()`, `chat()`, `parse_action()` · `retrieval.py` `build_context()`

### Q2. How does the frontend work?

The frontend is **Streamlit**. It turns a normal Python script into a web page.

- **The script runs again from top to bottom on every action** (a click, a typed question). This is the main idea of Streamlit. There is no HTML or JavaScript in our project.
- **State** must survive these re-runs. We keep it in `st.session_state`: the chat history (`history`) and the example button that you clicked (`pending`).
- **Order in `app.py`:** page settings → check that Ollama is ready (`ollama_ready()`; if not, show a red error and stop) → sidebar (method, thinking box, example buttons, Clear chat, coverage, schema) → draw the old messages → wait for input (`st.chat_input`) → call `agent.ask()` with a spinner → `show_result()` → add to history.
- **`show_result()`** shows the answer text, the final SQL, a table (`st.dataframe`), a bar chart **only if** the result has one text column and one number column and 2 to 30 rows, three metrics (time, SQL runs, self-fixes) and an expander with every step.
- The browser and Streamlit talk over a websocket. The frontend and the agent run **in the same Python process**. There is no REST API between them.

> **Code:** `app.py` `ollama_ready()`, `show_result()`, `EXAMPLES`, `COVERAGE`; `st.session_state["history"]`

### Q3. How is the model (the backend) deployed?

- The model runs inside the **Ollama server**, a separate program on `127.0.0.1:11434`. It offers a small web API: `/api/chat` (our questions), `/api/embed` (RAG vectors), `/api/tags` (the list of installed models, used by `ollama_ready()`).
- The model files live in Ollama's own folder (`~/.ollama`). `ollama pull` puts them there.
- On the **first request**, Ollama loads the model into GPU memory (a few seconds). It keeps the model loaded for about 5 minutes after the last request, then unloads it. So the first question after a pause is slower.
- Our "backend code" (`agent.py`, `retrieval.py`, `knowledge.py`) is not a service. It is a library inside the Streamlit process.
- Nothing is deployed to a cloud. There is no Docker image. This is on purpose: the project goal is a fully local system.

> **Code:** `agent.py` constants `OLLAMA`, `MODEL`; `retrieval.py` `embed()`; `README.md` steps 1 to 3

### Q4. How does feedback go from the model to the database, and back?

Two directions. The model never touches the database. **Our code sits in the middle.**

- **Model to database:** the model writes an SQL *string*. `run_sql()` checks it (one SELECT only), applies the 30 s limit, runs it on the read-only connection and reads at most 50 rows.
- **Database to model:** `run_sql()` turns the rows into text (`col1 | col2` and one line per row) or into the error message. The text is added to the conversation as a new "user" message that starts with `RESULT:` or `ERROR:`.
- **Hints:** if the result is an error, empty or a repeat, our code adds facts to that message (`columns_hint()`, `value_hint()`). To make these facts, our code runs its own small queries on the database (for example the distinct values of a column). The model does not ask for them.
- The conversation is just a growing list of messages: system prompt, your question, the model's JSON, the result, the model's next JSON, and so on. The model has no other memory. Each call to Ollama sends the whole list again.

> **Code:** `agent.py` `run_sql()`, `columns_hint()`, `value_hint()`, and the `messages.append(...)` lines in `_ask()`

### Q5. How does the model verify the answer?

**Honest answer: it mostly does not.** The system has several weak checks and no real verification of meaning.

| Check | What it catches | What it misses |
|---|---|---|
| The database runs the SQL | Wrong column or table names, bad syntax | Valid SQL that answers a different question (`dest` instead of `origin`) |
| Empty or zero result hint | A wrong filter value (`carrier = 'Spirit'`) | A real zero |
| Repeat detection | Loops | Different wrong queries |
| Rules in the prompt ("say if the data does not have it") | Some missing-data cases | Many of them (complaints by airport) |
| You (the user) | Everything you can see: the app shows the SQL and the table | Mistakes you do not read |
| The evaluation (offline) | Overall quality against gold SQL | Nothing at run time |

Also: **the sentence is not checked against the rows.** The model writes the sentence from the result text. It can misquote a number or do bad arithmetic (for example in a unit conversion).

A real fix would add a check step: ask the model, or a rule, "does this result answer the question that was asked, with the same entity, filter and period?", and compare the numbers in the sentence with the rows. We did not build it. It is the main next step.

### Q6. How does the model give the answer?

- When the model decides it has enough, it replies with `{"action":"answer","answer":"..."}`. The loop stops and `ask()` returns the text.
- The `answer` text is **written by the model** from the last result in the conversation.
- **The table and the SQL in the app are not from the model's answer.** They are the rows and the SQL of the **last successful query** (`last_rows`, `last_sql`). Usually that is the query the answer is based on. If the model ran several queries, they can differ. Always read the SQL.
- If the loop uses all 5 steps or 120 seconds, the answer is `(no answer: step limit reached)`, `finished` is `False`, and the app shows a yellow warning and the steps.
- A follow-up question sends the last 3 answers (question, SQL, answer) in front of the new question.

> **Code:** `agent.py` `_ask()` (the `else` branch returns the answer; the last lines return the "step limit" result), `app.py` `show_result()`

### Q7. How is the app deployed locally?

Five steps (the README has them, in `code/README.md`):

1. Install **Ollama** (one program, runs in the background).
2. `ollama pull qwen3:4b` and `ollama pull nomic-embed-text` (3.2 GB, once).
3. `pip install -r requirements.txt` (Streamlit and pandas, pinned versions).
4. `streamlit run app.py` in the `code` folder. Streamlit starts a web server on port 8501.
5. Open http://localhost:8501.

Details that matter:
- The database `data/flights.db` is **in the zip**, so there is nothing to build.
- `.streamlit/config.toml` makes Streamlit listen on **localhost only** (see the security note below).
- There are **two ports**: 11434 (Ollama) and 8501 (Streamlit). Both stay on your computer.
- The CLI `python agent.py "question"` uses the same agent without the web page.
- The Windows risk is the database path. We use `Path.as_uri()` so a path such as `C:\...` works. It is not tested on Windows yet.

> **Code:** `README.md` quick start, `requirements.txt`, `.streamlit/config.toml`, `agent.py` `DB_URI`, `make_zip.sh`

---

### Design topics you may be missing

| Topic | What our system does | Status |
|---|---|---|
| **Concurrency and capacity** | One question runs at a time on the model. Streamlit can serve several browser tabs, but they share one GPU, so they wait for each other. | Fine for a demo with one user. Not built for many users. |
| **State and persistence** | Chat history is in `st.session_state` only. A browser refresh clears it. Only the log file persists. | OK for a demo. No user accounts. |
| **Configuration** | Environment variables `SQL_MODEL`, `SQL_LOG`, `MODE`; constants at the top of `agent.py`; `.streamlit/config.toml`. | OK. Not in one config file. |
| **Failure handling** | Ollama down or model missing: red message and stop. SQL error: fed back. Slow query: 30 s limit. Slow question: 120 s limit. Model call: 300 s timeout. | A missing `flights.db` is **not** handled with a friendly message. |
| **Cold start** | The first question after 5 idle minutes reloads the model. | Not handled. We could send a warm-up request when the app starts. |
| **Security and privacy** | Database read-only. SELECT only. Ollama listens on `127.0.0.1` only. **We found today that Streamlit listened on all interfaces**, so anyone on the same Wi-Fi could open the demo. Fixed with `.streamlit/config.toml` (`address = "localhost"`). Streamlit usage statistics are off. No login. The log file keeps your questions on disk. | Good for local use. Not safe to expose to a network without a login. |
| **Prompt injection** | Users type only questions. The database holds public numbers and names, not user text. The risk is low. | Accepted. |
| **Observability** | One JSON line per question in `logs/queries.jsonl`. No dashboard, no alerts. | Enough to find failures by hand. |
| **Data pipeline (offline)** | `dl_bts.sh` → `build_db.py` → `extend_db.py` → `parse_complaints.py`. It runs once, before the app. The app never changes the data. | Done. The FAA registry is a snapshot, so a rebuild is not identical. |
| **Reproducibility** | Pinned packages, Ollama version and model digests (README). Temperature 0, but results still moved 2 to 4 points between runs. | Documented. |
| **Testing** | 31 unit tests, 3 live tests, a 52-question evaluation. | Done. No automatic run on each change. |
| **Latency budget** | Prompt about 1,000 tokens read in well under a second. Each model call about 1 second. Database a few milliseconds. | Typical 2 to 5 s. Worst case capped at 120 s. |
| **Caching** | Embeddings are cached (`data/embeddings.json`). Gold results are cached. Questions and answers are **not** cached. | Fine. |
| **Not built on purpose** | Login, rate limits, streaming of tokens, a second model as fallback, a cloud deployment. | Out of scope for a local single-user project. |

---

## 14. Follow-up questions on the design

### F1. Which are the two models?

| | `qwen3:4b` | `nomic-embed-text` |
|---|---|---|
| Type | **Language model** (writes text) | **Embedding model** (turns text into numbers) |
| Size | 4.0 billion parameters, 4-bit (Q4_K_M), 2.5 GB file | 137 million parameters, 16-bit (F16), 274 MB file |
| Context window | 262,144 tokens (we use 8,192) | 2,048 tokens |
| Output | Text (our JSON replies) | A vector of 768 numbers per text |
| Used for | Writing SQL and the final answer | RAG only: finding the closest notes and examples |
| Used in | Every question, every method | Only when the method is **RAG** (and once to build `data/embeddings.json`) |
| Code | `agent.py` `chat()`, constant `MODEL` | `retrieval.py` `embed()`, constant `EMBED_MODEL` |

Zero-shot and few-shot use only the first model. RAG uses both. Both run inside the same Ollama server.

### F2. Which one is "the language model", and what does it do here?

The language model is **`qwen3:4b`**. In our system it is the only part that "thinks". It does four jobs:
1. **Reads** the prompt (rules, schema, notes, examples, your question, and the results so far).
2. **Writes SQL** from your question.
3. **Fixes SQL** after it reads an error or a hint.
4. **Decides when to stop** and **writes the final answer** in plain English.

It does not run SQL, it does not touch the database, and it has no memory between calls (we send the whole conversation each time).
The embedding model does not write anything. It only measures how similar two texts are.

### F3. Which part of the code extracts the SQL from the model's response?

Two small steps, both in `agent.py`:
1. **`parse_action(text)`** turns the model's reply (a string) into a Python dictionary. It removes any `<think>...</think>` text, then calls `json.loads`.
   If that fails, it searches for the first `{...}` in the text. If there is none, it treats the whole reply as a final answer.
2. In **`_ask()`**, the line `if act.get("action") == "run_sql" and act.get("sql"):` takes `act["sql"]` and passes it to `run_sql()`.

Because we force the JSON shape (`ACTION_SCHEMA`), the reply is almost always valid JSON, so the extraction is simple. We do not search the text for SQL keywords.

### F4. What is "the agent code inside the Streamlit process"?

- **A process** is one running program. The Streamlit process is one Python interpreter that runs `app.py` and serves the web page.
- `app.py` starts with `import agent`. Python then loads the file `agent.py` into the **same process**, in the same memory.
- When the app calls `agent.ask(...)`, it is an **ordinary function call**. There is no network call, no API and no second server.
- "The agent code" means the functions in `agent.py`: the loop (`_ask`), the safety guard and runner (`run_sql`), the hints (`columns_hint`, `value_hint`), the parser (`parse_action`), and the logger (`log_query`).
- So **agent = code (controller) + model (brain)**. The code runs inside Streamlit. The model runs inside Ollama. The code calls the model over HTTP.
- Trade-off: it is simple and fast, but the web page waits (blocked, with a spinner) while the agent works. Two users at the same time would wait for each other.

### F5. The result of `run_sql()`: who gets it, and how?

`run_sql()` returns three values, `(ok, text, rows)`, to its **caller**, the loop in `_ask()`. Then `_ask()` sends the data to four places:

| Value | Goes to | How | Why |
|---|---|---|---|
| `text` (a text table, or the error) | **the model** | Added to the `messages` list as a new "user" message that starts with `RESULT:` or `ERROR:`, plus a hint. The next `chat()` call sends the whole list to Ollama as JSON. | The model must read the result to decide the next step. |
| `rows` and the column names | **the app** | Saved in `last_rows`, `last_cols`, `last_sql`. They are returned in the result dictionary. `show_result()` builds a table (and maybe a chart). | You see the real rows, not only the model's sentence. |
| `ok`, `sql`, `text` for every step | **the step list** | Appended to `steps`, returned with the result. | The "Agent steps" expander, and the counters (SQL runs, self-fixes). |
| The final dictionary | **the log file** | `ask()` calls `log_query()`. | Finding failures later. |

The model never receives the raw database rows as Python objects. It only reads the text (at most 50 rows).

### F6. What should we do for verification? Does the project requirement mention it?

**The requirement does not mention verification.** I read `Course_Project.pdf` fully. What it does ask for:
- **Deployment (explain the setup):** model name and version, model size, runtime, hardware, memory and latency considerations, quantization. Our README and slides cover these.
- **Adaptation:** prompt engineering, retrieval, LoRA, or another justified method. We use prompt engineering and retrieval (RAG).
- **Evaluation:** only two items: "several representative example outputs" and "discussion of strengths and weaknesses".
- **Presentation (15 points):** goal, model choice, local setup, adaptation, example outputs, evaluation results, limitations and lessons.
- **Submission:** one zip with a folder `code`, the slides, and **the final demo**.

So our 52-question evaluation goes **beyond** the requirement. Runtime verification is a product-quality topic, not a course rule.

**What we should do (my recommendation, ranked):**
1. **Now (no code change, no new evaluation):** present verification honestly as a **limitation and next step**. Slide 11 already says the agent can answer a different question than the one asked. That satisfies "strengths and weaknesses" and "limitations and lessons".
2. **Optional, small and safe:** a rule-based check in the **app only** (not in the agent). It compares the numbers in the model's sentence with the numbers in the table, and shows a small warning if a number does not appear. It catches a misquoted number. It does not catch a wrong entity (Air India), and it does not change the evaluation results.
3. **Later (not before the deadline):** a **check step** in the agent. After the last result, ask the model: "Does this result answer the question with the same entity, filter and period?" and let it retry or refuse. It would need a new full evaluation (about 10 minutes) and could break answers that are right today.

Our time left is short, so I recommend option 1 and, only if time is left after the slides, option 2.

---

### F7. Detailed system design and flow diagrams

#### A. Components and data stores (what runs where)

![A. Components and data stores](diagrams/a_components.png)

#### B. One question, step by step (who sends what to whom)

| # | From | To | What is sent |
|---|---|---|---|
| 1 | User | `app.py` | The question (typed or button) |
| 2 | `app.py` | `agent.py` | `ask(question, mode, think, history)` |
| 3 | `agent.py` | `retrieval.py` | `build_context(mode, question)`. Called in every mode. `zero` returns empty text. `few` returns the 4 fixed examples (`FEWSHOT_IDX`) with no search. `rag` continues with steps 4 to 6. |
| 4 | `retrieval.py` | Ollama (`nomic-embed-text`) | `embed(question)` (RAG only) |
| 5 | Ollama | `retrieval.py` | A vector of 768 numbers (RAG only) |
| 6 | `retrieval.py` | `agent.py` | RAG: top 4 notes and top 3 similar examples. Few-shot: the 4 fixed examples. Zero-shot: nothing. |
| 7 | `agent.py` | `flights.db` | `get_schema()`: table and column names |
| 8 | `agent.py` | Ollama (`qwen3:4b`) | `chat(messages)`: rules + schema + notes + examples + question |
| 9 | Ollama | `agent.py` | JSON action, e.g. `{"action":"run_sql","sql":"SELECT ..."}` |
| 10 | `agent.py` | `flights.db` | `run_sql(sql)` after `parse_action()`; guard, read-only, 30 s limit |
| 11 | `flights.db` | `agent.py` | Rows, or an error text |
| 12 | `agent.py` | Ollama | `RESULT:` or `ERROR:` plus a hint (`columns_hint`, `value_hint`) |
| | | | **Steps 8 to 12 repeat** (at most 5 steps, at most 120 s) until the model sends `{"action":"answer"}` |
| 13 | `agent.py` | `agent.py` | `log_query()` writes one line to `logs/queries.jsonl` |
| 14 | `agent.py` | `app.py` | A dictionary: answer, sql, rows, columns, steps, errors, seconds |
| 15 | `app.py` | User | `show_result()`: sentence, SQL, table, chart, metrics |

**What are the "top 4 notes" and "top 3 examples" (steps 4 to 6)?**
- **Notes** are the 20 entries of `DOCS` in `knowledge.py`: short facts about the data that the schema does not show (for example, baggage has two rows per month for four airlines). **Examples** are the 19 question and SQL pairs in `EXAMPLES`.
- The 39 items are embedded once and cached in `data/embeddings.json`. The cache is rebuilt only when `knowledge.py` changes.
- For each question, `retrieve()` embeds the question, computes cosine similarity with every item, and takes the 4 best notes and the 3 best examples. Notes and examples are ranked separately, so the prompt always gets both kinds.
- **What is embedded:** the current question. On a follow-up, `_ask` embeds the previous question joined to the current one (only the last question, not all 3 remembered turns), because "and for JFK?" alone has no topic. The model itself sees the last 3 turns in its prompt.
- The text gets the prefixes `search_query:` (question) and `search_document:` (stored items), which `nomic-embed-text` expects.
- **Code:** `retrieval.py` (`retrieve`, `_load`, `embed`, `_cos`), `agent.py` (`_ask`, variable `retrieval_q`), `knowledge.py` (`DOCS`, `EXAMPLES`).

Picture of the same path (steps 1 to 15 are in the table):

![One question: the actors](diagrams/b_sequence.png)

#### C. The decision flow inside the loop

![C. Decision flow inside the loop](diagrams/c_loop.png)

#### D. The offline data pipeline (runs once, before the app; the app never changes the data)

![D. Offline data pipeline](diagrams/d_pipeline.png)

#### E. The evaluation flow (offline, separate from the app)

![E. Evaluation flow](diagrams/e_eval.png)

> **Code:** `app.py`, `agent.py` (`ask`, `_ask`, `run_sql`, `parse_action`, `columns_hint`, `value_hint`, `log_query`), `retrieval.py` (`build_context`, `retrieve`, `embed`), `evaluate.py` (`run`, `same_result`, `summary`), `build_db.py`, `extend_db.py`, `parse_complaints.py`, `dl_bts.sh`

### F8. Six more questions (chat and think, errors, memory, final answer, checking the database, evaluation)

**1. `raw, _meta = chat(messages, think)`: what it does and what `think` is for**
- `chat()` in `agent.py` sends **one HTTP request** to Ollama (`/api/chat`) and waits for the reply. The request holds the model name, the whole `messages` list, `stream: false` (one full reply, no streaming), `format` (our JSON schema, so the reply is always valid JSON with an `action`), and `options` (`num_ctx` 8192, `temperature` 0).
- It returns two values. `raw` is the text of the model's reply (the JSON string). `_meta` is the full response dictionary from Ollama (timings and token counts). The loop uses only `raw`; the underscore means "not used here".
- **`think`** is a switch for Qwen3's "thinking mode". Off (default): the model writes the JSON action at once. On: the model first writes a long step-by-step reasoning, then the action. We measured it: about 3 points better on 35 questions but 90 times slower (307 s against 3.5 s). That is why it is off. The sidebar checkbox in `app.py` sets it. `parse_action()` removes any `<think>` text before reading the JSON.
- **Code:** `agent.py` (`chat`, `parse_action`, `_ask`), `app.py` (thinking checkbox).

**2. How does the model know that the SQL was wrong or the result was wrong?**
- It does not know by itself. **Our code tells it.** `run_sql()` returns either rows or the database error text. `_ask()` adds that text to the conversation as a new message that starts with `RESULT:` or `ERROR:`. The model reads it like any other text.
- **A SQL error** (for example `no such column: f.year`) is easy: the database says so, and `columns_hint()` adds the real columns.
- **A wrong result** is harder. The database cannot tell that a result is wrong. We only detect two cases by rule: an **empty result** (or a single 0), where `value_hint()` adds the real values of the column, and a **repeated SQL**, where we say "do not repeat". If the SQL runs and returns plausible rows that answer a different question (Air India answered with United's data), nothing detects it. This is the verification gap in F6.
- **Code:** `agent.py` (`run_sql`, `columns_hint`, `value_hint`, hint selection in `_ask`). See also Q4 and section 7.

**3. Do `qwen3:4b` and `nomic-embed-text` remember earlier questions and answers?**
- **No, neither remembers anything.** Both are stateless. Ollama keeps the model loaded in memory, but it does not keep your conversation. Every request must carry everything the model should know.
- **Inside one question:** the memory is the `messages` list in `_ask()`. It grows each step (system prompt, question, model JSON, `RESULT:`, ...) and the whole list is sent again at every step.
- **Across questions:** the memory is **our code**. `app.py` keeps the finished turns in `st.session_state`. It passes the last 3 (question, SQL, answer) to `ask(..., history)`, and `_history_text()` writes them into the prompt as "Conversation so far". "Clear chat" empties the list. This is how "and for JFK?" works.
- **Embedding model:** it receives one text and returns one vector. For a follow-up we embed the previous question plus the new one (see the note above the one-question picture). The model itself remembers nothing.
- **Code:** `agent.py` (`_history_text`, `_ask`, `MAX_HISTORY`), `app.py` (`st.session_state`, Clear chat).

**4. How does it know that a reply is the final answer? (step 12 of the table)**
- Ollama does not know. **The model decides, and our code reads the decision.** The forced JSON schema allows two actions: `run_sql` or `answer`. The model sets `"action":"answer"` and writes `"answer":"..."` when it believes it has enough. `_ask()` checks `act["action"]`. If it is `answer`, the loop stops and returns that text with `finished = True`.
- Our code also **stops the model from the outside** when it does not stop itself: 5 steps, or 120 s. Then `finished = False` and the app shows that no answer was found.
- Note on numbering: the table (steps 8 to 12) repeats until the model sends `answer`. Ollama only produces text and does not control the loop.
- **Code:** `agent.py` (`ACTION_SCHEMA`, `parse_action`, the `if action == "answer"` branch in `_ask`, `MAX_STEPS`, `TIME_BUDGET_S`).

**5. Can I connect to the database myself to check a result?**
Yes. It is a normal SQLite file: `code/data/flights.db`. Three ways:
- **Command line (nothing to install on macOS):** `sqlite3 -readonly code/data/flights.db` and then type the SQL from the app, ending with `;`. Useful commands: `.tables`, `.schema flights`, `.headers on`, `.mode column`.
- **Python:** `import sqlite3; c = sqlite3.connect("file:code/data/flights.db?mode=ro", uri=True); print(c.execute("SELECT COUNT(*) FROM flights").fetchall())`
- **A GUI:** DB Browser for SQLite (free) opens the file. Open it read-only.
- The app's "SQL" expander shows the exact query. Copy it, run it yourself, and compare the rows. Open it **read-only** and do not run it while an evaluation is running on a slow laptop; reads are safe, writes would corrupt our test data.

**6. The evaluation flow, the gold SQL and why 52 questions**
- **Flow** (picture E in F7; section 8 has the details): for each of the 52 questions, the agent produces a final SQL and its rows. Separately, the **gold SQL** is run once on the same database. `same_result()` compares the two row sets. Match = correct. All results go to `results/qwen3-4b_<mode>.jsonl`, and `summary()` prints the table per level.
- **Gold SQL:** the correct query for a question, written by us and checked by hand. It is the answer key. We compare **results, not SQL text**, because two different queries can be equally correct. Example: question 1 "How many flights are in the database?" has gold `SELECT COUNT(*) FROM flights`.
- **Why 52?** It is not a magic number. We wrote questions in three levels to cover the skills a data analyst needs: 16 on one table (L1), 17 with filters and groups (L2), 19 with joins (L3, the hard part). The count is a practical size we chose for the time we had (check with Karuna if you remember a stricter rule). More questions would give a better estimate but each one needs a hand-checked gold SQL and costs about 10 minutes of run time per method. The price of a small set is the noise: one question is 1.9 points, and results moved 2 to 4 points between runs. Say this honestly in the Q&A.
- **Code and details:** `eval_questions.json`, `evaluate.py` (`run`, `gold_rows`, `same_result`, `summary`), section 8 above.

---

## Update log

| Date | What changed |
|---|---|
| 2026-11-27 | Added a **Code:** box to sections 2 to 9 and 12 with pointers (file and function names, no line numbers) for each idea. |
| 2026-11-27 | Measured the real prompt sizes (790 / 970 / 1,180 tokens) and replaced my earlier guess in section 5. Rewrote the "why not put everything in the prompt" paragraph. |
| 2026-11-27 | **Correction:** 8,192 tokens is our own `num_ctx` setting, not the model's context window (it is 262,144). Fixed section 3, section 5 and the glossary. Added a full explanation of quantization and Q4_K_M. |
| 2026-11-29 | Built the 13-slide deck `slides/Flights_Data_Analyst_Final.pptx` (speaker notes in each slide). Example slide uses q50, q35, q9 and q21; q21 is a case where zero-shot is right and RAG is wrong. |
| 2026-11-29 | Expanded "Why evaluate" in section 8: the purpose of the evaluation flow (fair comparison, method choice, checking each fix, weak spots, course requirement, what it is not). |
| 2026-11-29 | Added F8: what `chat()` and `think` do, how the model learns about errors, memory (neither model remembers; our code does), who decides the final answer, how to open the database yourself, and the evaluation flow, gold SQL and why 52 questions. |
| 2026-11-29 | Added an explanation of what the top 4 notes and top 3 examples are and what text is embedded (current question; plus the previous question on follow-ups). |
| 2026-11-29 | Fixed step 3 of the one-question table: `build_context(mode, question)` runs in every mode (zero: empty, few: 4 fixed examples, rag: embed and retrieve). |
| 2026-11-29 | Replaced the text-art diagrams with rendered images in `diagrams/` (PNG, from `.dot` sources; redraw with `dot -Tpng x.dot -o x.png`). The one-question sequence is now a numbered table plus a picture. |
| 2026-11-29 | Added section 14: follow-up answers (the two models, the language model's job, where SQL is extracted, what "agent code inside Streamlit" means, where `run_sql()` results go, what the project requirement says about verification) and five detailed diagrams (components, one-question sequence, loop decisions, data pipeline, evaluation flow). |
| 2026-11-29 | Added section 13 (system design: the seven questions and the design topics that are easy to miss). Found and fixed that Streamlit listened on all interfaces (`.streamlit/config.toml`). |
| 2026-11-27 | Real check of 2024 data (results in section 4): flights, fares and finance complete; complaints unverified. |
| 2026-11-27 | Rewrote "Why 2025 and not 2024" with checked facts (DB1B 2025 Q3 and Q4 return 404; 2024 is complete). The real reason to stay is time, not the FAA snapshot. |
| 2026-11-27 | Added the term "inference engine" (section 2 and glossary). |
| 2026-11-27 | File created. Covers the whole project up to the hardening round: local model, SQL, database, agent loop, RAG, hints, evaluation, product parts, incidents, glossary, Q&A. |
