# Proposal draft (working copy; final goes to PDF, max 2 pages)

## 1. Team Information
- **Neeraj Kumar Singh:** local deployment (Ollama, model setup, latency and memory measurements), the agent loop and its tools (schema lookup, SQL execution, self-correction), and the Streamlit chat page.
- **Karuna Chapagain:** dataset preparation (download, cleaning, loading into SQLite, column descriptions), the evaluation question set with reference SQL and answers, and the evaluation script.
- **Both:** prompt and retrieval design, error analysis, the final slides and the presentation.

Deployment runs on Neeraj's Apple M4 Pro laptop (24 GB RAM). Karuna's dataset and question-writing work runs on Karuna's Windows laptop and does not need a GPU; the evaluation runs on the M4 Pro, where the model is deployed.

## 2. Proposed Application
**"Ask the Flight Data": a local text-to-SQL agent for U.S. airline operations.**

Airline and airport analysts ask questions such as: *Which airline had the most delays at Newark in December? Do older aircraft models have more delays? Which routes have the worst on-time rate? How much do storms increase cancellations at JFK?* The answers are in public U.S. government data, but finding them means joining several large tables and writing SQL.

We will build a chat agent that answers such questions in plain English. A small open-weight model runs locally. It reads the database schema, writes a SQL query, runs it on a local SQLite database, corrects the query if it fails, and explains the result in one or two sentences.

**Data (real, public data; one year, 2024).** Core tables (built in week 1):
| Table | Source | Size (approx.) |
|---|---|---|
| flights: date, airline, flight and tail number, origin, destination, scheduled and actual times, delay minutes and causes, cancellations, diversions | Bureau of Transportation Statistics (BTS), Reporting Carrier On-Time Performance | about 7 million rows |
| airlines | BTS carrier code lookup | about 20 rows |
| airports | BTS airport lookup | a few thousand rows |
| aircraft: tail number, year built, model code | FAA Releasable Aircraft Database (MASTER file) | about 300,000 rows |
| aircraft_models: manufacturer, model, seats, engines | FAA Aircraft Reference file (ACFTREF) | tens of thousands of rows |
| weather: daily precipitation, snow, wind at the largest airports | NOAA daily weather records | a few thousand rows |
| route_traffic: passengers, seats, load factor per route, airline and month | BTS T-100 Segment | hundreds of thousands of rows |
| holidays | U.S. federal holiday calendar | about 10 rows |
| cancellation_codes | BTS lookup | 4 rows |

Extended tables (week 2, if on schedule), chosen to serve two kinds of users:
| Table | Source | Traveler questions | Business questions |
|---|---|---|---|
| fares: average fare per route, airline and quarter | BTS DB1B (10% ticket sample) | "Cheapest airline from Newark to Orlando? Is the cheap one also late more often?" | "Fare per mile by route; does price follow on-time performance?" |
| baggage: mishandled bags and wheelchairs per airline and month | BTS mishandled baggage and wheelchair data (monthly, by airline) | "Which airline is least likely to lose my bag?" | "Service quality against market share" |
| complaints: consumer complaints per airline and month | DOT Air Travel Consumer Report | "Which airline gets the fewest complaints per passenger?" | "Do delays drive complaints?" |
| airline_fuel: fuel used and cost per airline and month | BTS Form 41, Schedule P-12(a) | - | "Fuel cost per flight or per seat by airline" |
| airline_finance: revenue and expenses per airline and quarter | BTS Form 41 financial data (income statement, Schedule P-1.2) | - | "Revenue per passenger against on-time rate" |

Flights join to airlines, airports, aircraft, weather (airport and date), holidays (date), route_traffic (route, airline, month) and cancellation codes; aircraft join to aircraft models. This gives 9 core tables (14 with the extension), millions of rows and real multi-table joins.

**Why it is interesting:** text-to-SQL lets people who do not know SQL use real data, and the answer is either correct or not, so the system can be measured objectively. It tests what a small local model can do on a realistic database: write correct joins and filters over millions of rows, decode cryptic codes (airline and airport codes, delay-cause fields), use tools, and recover from its own errors. Local deployment matters in practice, because companies often cannot send internal operational data to cloud AI services.

**Final demo:** a Streamlit chat page with two example personas: a **traveler** ("Which airline should I fly from Newark to Orlando in December: cheapest, most on time, fewest lost bags?") and an **airline or airport analyst** ("Which routes have high load factors and poor on-time rates?"). The user types a question. The page shows the generated SQL, the result table, a short explanation and, for some questions, a chart. We also show a case where the model fails and how the self-correction step responds.

## 3. Model Choice
**Main model: Qwen3-4B** (Alibaba Qwen team, open weights, Apache 2.0 license; about 4 billion parameters; we use the instruct version available in Ollama).

Why this model:
- It is one of the course's suggested models and is small enough to run on a laptop.
- It supports tool calling and structured (JSON) output, which our agent needs to call the schema and SQL tools.
- It is trained on a large amount of code, which helps SQL generation.
- It has a long context window, so the schema description and a few examples fit in one prompt.

**Comparison model (if time allows): Llama 3.2 3B** or Phi-4-mini-instruct, run on the same questions, to show how model choice changes accuracy and speed.

## 4. Deployment Plan
- **Device:** Apple MacBook with M4 Pro chip and 24 GB unified memory (Neeraj's laptop). No cloud service is used; no data leaves the machine.
- **Runtime:** Ollama, which serves the model through a local API that the Python agent calls.
- **Quantization:** 4-bit (Ollama's default Q4_K_M), so the model file is about 2.5 GB.
- **Expected memory:** about 3 to 5 GB while running (model weights plus the context cache), well within 24 GB.
- **Storage:** about 3 GB for the model; about 1 to 2 GB for one year of flights and the lookup tables in SQLite (with indexes on date, airline, airport and tail number).
- **Latency:** we will measure tokens per second and seconds per question (including retries), and report them. If answers are too slow, we will shorten the prompt or turn off the model's "thinking" mode.

## 5. Adaptation Plan
We adapt the model without full fine-tuning, in three layers. We measure each layer's effect on the same questions.

1. **Prompt engineering (baseline).** A system prompt with the task rules (SQLite dialect, read-only SELECT queries, output as JSON), the relevant table descriptions, and a few fixed example questions with their SQL (few-shot).
2. **Retrieval-augmented generation (RAG).** The flights table alone has about 100 columns, many with cryptic names and codes (for example CRSDepTime stored as hhmm, delay-cause minutes, cancellation codes A to D), and the 9 to 14 tables together are too much for a small model to read well in one prompt. We write a short description for each table and column, a glossary of terms and codes (for example "on-time" = arrival delay under 15 minutes, airline and airport codes) and a bank of example question-to-SQL pairs. These are embedded with a local embedding model (for example nomic-embed-text through Ollama) and stored in a local vector store (ChromaDB). For each question, the agent retrieves only the most relevant columns, terms and examples and puts them in the prompt.
3. **Self-correction loop.** If a query fails or returns an empty result, the error message goes back to the model, which rewrites the query (at most 3 attempts).

**Optional (if time allows): LoRA** on a few hundred question-to-SQL pairs for our schema, using MLX on the M4 Pro, compared against the RAG version.

## 6. Evaluation Plan
**Test set.** 40 questions written by the team, each with a reference SQL query and its result, checked by hand before the agent is run. Four levels, 10 questions each:
1. Single table: counts and filters ("How many flights left Newark in December 2024?")
2. Aggregation and grouping ("Average arrival delay by airline")
3. Joins across 2 to 3 tables ("Average delay by aircraft manufacturer"; "On-time rate on snowy days at JFK")
4. Hard: tables at different levels of detail, or several steps (the traveler and analyst questions, for example "Newark to Orlando in December: cheapest, most on time, fewest lost bags")

The example question-to-SQL pairs used for retrieval are kept separate from the 40 test questions, so the agent never sees a test answer.

**Metrics** (for each level and overall):
- Valid SQL rate: the query runs without an error.
- Execution accuracy: the result matches the reference result (row order ignored unless the question asks for an order; small rounding differences allowed).
- Retries used, and seconds per question.
- Memory use and tokens per second of the deployed model.

**Comparisons (ablation).** We run the same 40 questions with: (a) prompt only, (b) prompt + RAG, (c) prompt + RAG + self-correction. If time allows, we repeat (c) with a second model. This shows how much each adaptation step adds.

**Qualitative analysis.** We show representative outputs: a correct answer, a query fixed by self-correction, and a failure. We group the errors by type (wrong column, wrong join, missing filter, wrong definition such as "on-time", wrong level of detail) and discuss strengths and weaknesses.

## 7. Timeline (Nov 4 to Nov 30)
| Week | Neeraj | Karuna |
|---|---|---|
| 1 (Nov 4-10) | Install Ollama and Qwen3-4B; measure memory and speed; prompt-only baseline | Download and load the 9 core tables into SQLite; indexes; table and column descriptions |
| 2 (Nov 11-17) | Agent loop (schema tool, SQL tool, self-correction); RAG index in ChromaDB | 40 test questions with reference SQL; example bank and glossary; extended tables if on schedule |
| 3 (Nov 18-24) | Streamlit chat page; run the three comparisons | Evaluation script; first error analysis |
| 4 (Nov 25-30) | Second model (if time); demo | Final results tables; error analysis |
| Both, week 4 | Slides, presentation practice, code folder with setup instructions, submit the .zip by Nov 30 | |

**Risks and fallbacks.** If data preparation takes longer, we keep the 9 core tables and drop the extended ones. If answers are too slow, we shorten the retrieved context or turn off the model's thinking mode. If hard questions fail often, the agent splits them into smaller queries.
