# Flights Data Analyst: a local text-to-SQL agent

CSIT 559 course project. Team: Neeraj Kumar Singh and Karuna Chapagain.

You ask a question in plain English about 2025 US flights. A small language model (Qwen3-4B) running on your own
computer writes SQL, runs it on a local SQLite database, fixes its own errors and explains the result. No data leaves
the machine.

## Quick start (about 10 minutes)

The database is already included: `data/flights.db` (1.5 GB, 13 tables, 7 million flights).

1. **Install Ollama** (the local model runtime): https://ollama.com/download
2. **Download the two models** (about 3.2 GB in total):
   ```
   ollama pull qwen3:4b
   ollama pull nomic-embed-text
   ```
   Tested with Ollama 0.40.18, `qwen3:4b` (digest `359d7dd4bcda`) and `nomic-embed-text` (digest `0a109f422b47`).
   Check yours with `ollama list`; if the digest differs, results can differ slightly.
3. **Make sure Ollama is running.** The desktop app starts it automatically. Otherwise run `ollama serve` in a separate terminal.
4. **Install Python packages** (tested on Python 3.12 and 3.15; versions are pinned in `requirements.txt`):
   ```
   pip install -r requirements.txt
   ```
5. **Start the demo:**
   ```
   streamlit run app.py
   ```
   Open the address it prints (usually http://localhost:8501). The app listens on this computer only (`.streamlit/config.toml`). Use the example buttons in the sidebar (grouped for a traveler and for an airline analyst), or type a question.

The sidebar switches between the three adaptation methods (RAG, few-shot, zero-shot) and thinking mode.
You can ask follow-up questions such as "and for JFK?" (the agent sees the last 3 answers). "Clear chat" starts a new topic.
The sidebar also shows which months each table covers and where the data comes from.

### Query log
Every question is appended to `logs/queries.jsonl` (time, question, SQL, answer, number of SQL runs, errors, seconds).
The log stays on your computer. Switch it off with the environment variable `SQL_LOG=0`. Evaluation runs are never logged.

### Tests
```
python -m unittest -v test_agent
```
28 unit tests (SQL safety guard, JSON parser, hints, scoring, history, logging) run in under a second without Ollama.
`RUN_LIVE=1 python -m unittest -v test_agent` adds 3 end-to-end tests that need Ollama (simple count, unknown airline, follow-up).

### Command line instead of the web page
```
python agent.py "Which airline had the highest average arrival delay in 2025?"
```
Choose the method with the `MODE` environment variable (`zero`, `few` or `rag`; default `zero`):
macOS/Linux `MODE=rag python agent.py "..."`, Windows PowerShell `$env:MODE="rag"; python agent.py "..."`.

## Hardware and speed
- Developed on an Apple M4 Pro, 24 GB RAM. Model: `qwen3:4b`, 4-bit (Q4_K_M), 2.9 GB in memory, fully on the GPU.
- About 67 tokens/s. A typical question takes 2 to 5 seconds (RAG about 3.7 s on average in our test).
- It should also run on a laptop with 8 GB RAM or more (slower on CPU only). Disk: 1.5 GB for the database and about 3.2 GB for the models.

## What is in this folder

| File | Purpose |
|---|---|
| `app.py` | Streamlit chat demo |
| `agent.py` | The agent loop: schema, forced JSON output, read-only SQL tool, self-fix, stuck-loop hints (max 5 steps) |
| `knowledge.py` | Column notes and example question-SQL pairs used for few-shot and RAG |
| `retrieval.py` | RAG: embeds the notes and examples with `nomic-embed-text`, returns the closest ones for a question |
| `test_agent.py` | Unit tests (and 3 optional live tests) |
| `evaluate.py` | Runs the 52-question evaluation and prints execution rate and accuracy per level |
| `eval_questions.json` | 52 questions with gold SQL (16 one-table, 17 filter or group, 19 join) |
| `results/` | Saved evaluation results (`*.jsonl`) and cached gold answers |
| `build_db.py`, `extend_db.py`, `parse_complaints.py`, `dl_bts.sh` | Scripts that built the database (only needed to rebuild it) |
| `data/flights.db` | The finished SQLite database |
| `data/embeddings.json` | Cached embeddings for RAG (re-created automatically if missing) |

## Adaptation methods (no model training)
- **Zero-shot:** the schema and the question only.
- **Few-shot:** adds 4 fixed example questions with their SQL.
- **RAG:** retrieves the 4 most relevant column notes and the 3 most similar example queries for each question and adds them to the prompt.

## Database (13 tables, year 2025)
`flights` (7.0M rows, BTS on-time data), `airlines`, `airports`, `aircraft` and `aircraft_models` (FAA registry),
`cancellation_codes`, `route_traffic` (BTS T-100), `fares` (DOT DB1B, quarters 1 and 2 only), `airline_finance`,
`baggage`, `airline_fuel`, `holidays`, `complaints` (DOT consumer reports, January to July only).
The column notes in `knowledge.py` describe the traps (for example baggage has two rows per month for four airlines,
and FAA seat counts are certified maximums).

## Evaluation
Run `python evaluate.py zero few rag` (about 8 minutes on the M4 Pro). A question is correct only if the agent finishes
with an answer and the result of its final SQL matches the gold SQL result (extra columns allowed, numbers compared to
1 decimal).

Final results (after the error-feedback fixes described below; these are the saved files in `results/`):

| Method | Execution rate | Accuracy | One table | Filter / group | Join |
|---|---|---|---|---|---|
| Zero-shot | 88.5% | 63.5% | 87.5% | 76.5% | 31.6% |
| Few-shot | 94.2% | 73.1% | 87.5% | 82.4% | 52.6% |
| RAG | 94.2% | **84.6%** | 93.8% | 70.6% | 89.5% |

Run-to-run variation: we ran the whole evaluation three times with the final prompts, and zero-shot and few-shot moved by
2 to 4 points between runs (the model is set to temperature 0, but GPU arithmetic is not perfectly repeatable).
RAG stayed between 82.7% and 84.6%. With 52 questions one question is 1.9 points, so differences of one or two questions are noise.
The order zero-shot < few-shot < RAG held in every run. Average time per question: 2.5 s (zero, few) and 6 s (RAG);
a single question is capped at 120 s (one RAG question, q46, a fares join, reaches the cap and fails).

First version, before the fixes (saved in `results_v1_backup/` of the project folder, not in the zip): zero-shot 57.7%, few-shot 67.3%, RAG 78.8%.

The fixes were general, not tied to one question: when SQL fails with "no such column" the agent sends back the real
columns of the tables used; when a text filter returns nothing it sends back the real values of that column (and the
airline code list); the rules say to answer every part of a question and to say so when the data does not contain
what was asked (for example an airline that is not in the database); and two column notes were corrected.
We made these fixes after looking at failures on the same 52 questions, so the final numbers are somewhat optimistic
compared with a fresh test set.

Thinking mode was tested with RAG on the first 35 questions only (it took 307 s per question on average against 3.5 s):
82.9% against 80.0% without thinking on the same 35 questions. Its result file is partial.

## Data sources and coverage
All sources are public and contain only aggregates, no personal data.

| Table | Covers | Source |
|---|---|---|
| flights | Jan to Dec 2025, 14 US airlines | Bureau of Transportation Statistics (BTS), on-time performance |
| aircraft, aircraft_models | FAA registry snapshot (not limited to 2025) | FAA Releasable Aircraft Registry |
| airports | Airports with scheduled service | OurAirports |
| route_traffic | Jan to Dec 2025 | BTS T-100 segment data |
| fares | Q1 and Q2 2025 only, 10% ticket sample | DOT DB1B Market |
| airline_finance | 2025 quarters, 14 airlines | DOT quarterly financial review (Form 41) |
| baggage | 2025 monthly | DOT mishandled baggage reports |
| airline_fuel | 2025 monthly | BTS Form 41 Schedule P-12(a) |
| complaints | Jan to Jul 2025 only, per airline | DOT Air Travel Consumer Reports |

Because the FAA registry is a snapshot from the download date, aircraft joins are exact for current aircraft only.
We use 2025 because it is the newest full year of flight data. DOT and BTS had not published fares after Q2 2025 or
complaints after July 2025 when we built the database (2024 fares and flights are complete). Switching years would have meant
rebuilding the database and re-checking every evaluation question, so we kept 2025 and show the coverage in the app.

## Rebuilding the database (optional)
The shipped `data/flights.db` is the reference. To rebuild it you need the raw files in `data/raw/` (not included, 3 GB):
1. BTS on-time data, 12 monthly files: `./dl_bts.sh 2025`
2. FAA aircraft registry (`ReleasableAircraft.zip`, unzip to `data/raw/faa/`) and OurAirports `airports.csv`.
   Note: the FAA registry changes daily, so a rebuild will not be identical to the shipped database.
3. Extra files in `data/raw/extra/`: DB1B Market 2025 Q1 and Q2 (BTS PREZIP), T-100 segment, mishandled baggage and fuel
   Schedule P-12(a) (TranStats download forms), and the DOT consumer report PDFs.
4. `python build_db.py`, then `python extend_db.py`. For the complaints table, first run
   `uv run --no-project --with pymupdf python parse_complaints.py` (or `pip install pymupdf`).

## Limitations
- A 4B model often fails on joins without help (21% in zero-shot) and can get stuck repeating exploratory queries.
- Fares cover only the first half of 2025, complaints only January to July (DOT had not published later months).
- Small model, so answers can be wrong. The demo always shows the SQL so a person can check it.
