# RAG email personalisation

An LLM pipeline that drafts Dutch cold emails inviting small businesses (SMEs)
to take part in student innovation challenges. A person reviews every draft;
nothing is sent automatically.

- **v1** is my bachelor's thesis (BSc Business Analytics, University of
  Amsterdam, 2025), built for **De MKB Werkplaats**: retrieval over a
  spreadsheet of challenges, GPT-4, a Streamlit front end.
- **v2** (December 2026) rewrites the prompt to fix what the thesis evaluation
  found. It takes structured inputs and returns JSON, and code checks every
  draft against the prompt's rules before a person sees it.

The thesis is in [`docs/`](docs/). Every change from v1 to v2, with its
sources, is in [`docs/prompt-v2.md`](docs/prompt-v2.md).

## The problem

De MKB Werkplaats connects SMEs with student teams from MBO, HBO and university
programmes. Account managers wrote each invitation by hand, in about five and a
half minutes, and fewer than 6% of SMEs responded.

Two rules came from the account managers and shape everything here:

1. **A person sends every email.** The tool writes drafts; it is not an agent.
2. **No invented facts.** An email that promises something that does not exist
   costs more than a slow email.

## v1: the thesis

```
challenge name ──► similarity search (FAISS) ──► exact-title filter
                                                        │
                                  LLM call 1: extract this challenge's facts, per chunk
                                                        │
                                  LLM call 2: write the email (AIDA prompt)
                                                        │
                                                 draft for review
```

Each spreadsheet row is one challenge. Search results are filtered to the exact
title requested, because challenge titles are short and alike and the nearest
neighbour is often the wrong challenge. A first call keeps only the facts that
belong to that challenge; a second call writes the email from those facts.

**What the evaluation found.** An account manager scored five drafts on a
5-point rubric: mostly 4/5 on content, Dutch and personalisation, but 3/5 on
engagement. A draft took under 20 seconds against about 5.5 minutes by hand.
Her comments named the same faults several times:

- placeholders such as "[Naam ondernemer]"
- invented claims about earlier participants
- a wrong year
- 250–350-word emails
- hype subjects
- mixed u/je
- personalisation that stopped at name and industry

The same inputs also gave a different email on every run, so the output could
never skip review.

## v2: fix the faults, then check for them in code

```
challenge row (by exact title) ─┐
prospect, contact, signals ─────┼─► tagged user message ─► LLM ─► JSON ─► checks.py ─► reviewer
sender profile, settings ───────┘          (one call)
```

What changed:

- **A new system prompt** ([`prompt_v2.py`](prompt_v2.py)). It sets grounding
  rules (every fact cites a source id; gaps go to `missing_info`, never to a
  placeholder) and a 50–110-word limit. It asks for one question as the call to
  action, a choice of u or je, follow-up steps 2–4, and JSON output.
- **Structured inputs.** The model gets the sender, the offer, the prospect,
  the contact, dated business signals (a vacancy, a review, a news item) and
  the past examples, each in its own tag. The thesis version only knew the
  company name.
- **Checks in code** ([`checks.py`](checks.py)). Sixteen checks: placeholders,
  banned phrases, length, u/je mixing, links, numbers that appear in no input,
  exclamation marks, dashes, markdown, subject rules, one call to action,
  opening, exact company name, signature and opt-out, and source ids. The
  model's own `self_check` is recorded but not trusted.
- **One call instead of many.** v2 reads the challenge row directly by its
  title. In v1 the vector search plus the title filter could only ever return
  that row, so for a known title the embedding and the per-chunk extraction
  calls added cost without adding facts.

The v1 code and prompts are unchanged, so the thesis setup can still be run.

### Results: v1 versus v2

[`scripts/evaluate.py`](scripts/evaluate.py) runs both prompts on the same 12
fictional prospects with the same model and the same challenge rows, and runs
every email through the same checks. The report goes to `results/eval.md`.

### What waits

These are in the prompt document but not built yet, because each needs data or
a decision this repository does not have:

- **Hybrid retrieval** (BM25 + multilingual embeddings + reranking). It is
  worth adding once there are many past examples to choose from; with six
  challenges, direct lookup is exact.
- **Collecting signals automatically** from websites, vacancies, news and the
  Chamber of Commerce. The sample prospects have hand-written signals.
- **One LLM judge per failure mode** that code cannot see, such as tone or
  whether an example fits.
- **Logging in the CRM** (Pipedrive): prompt version, replies, positive replies
  and opt-outs, so the prompt is judged by replies and not by checks alone.
- **A legal check of who may be emailed.** Dutch law has required consent for
  commercial email to businesses since 2009, and an opt-out line does not
  replace it (see [`docs/prompt-v2.md`](docs/prompt-v2.md)).

## Running it

Data: the thesis used De MKB Werkplaats' own challenge spreadsheet, which is
not published. [`data/sample_challenges.xlsx`](data/sample_challenges.xlsx)
holds six invented challenges with the same columns.
[`data/sample_prospects.json`](data/sample_prospects.json) holds 12 invented
prospects, and [`data/sender_profile.json`](data/sender_profile.json) an
invented sender.

A key is needed: either an OpenAI API key, or the Azure OpenAI setup the
thesis used.

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then fill in one of the two options
streamlit run interface.py        # pick v2 or v1 at the top
python scripts/evaluate.py        # v1 versus v2, writes results/eval.md
```

Tests and lint need no key; every LLM call is stubbed:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q                         # 81 tests
```

## Layout

```
prompts.py              v1 prompts, as used in the thesis
core.py                 v1 pipeline: index, retrieval, extraction, generation; model setup
prompt_v2.py            v2 system prompt
outreach.py             v2 pipeline: tagged inputs, one call, JSON parsing
checks.py               the 16 code checks
interface.py            Streamlit app for both versions
scripts/evaluate.py     v1 versus v2 on the sample prospects
data/                   invented challenges, prospects and sender
tests/                  81 tests with the LLM stubbed
docs/                   the thesis, and the v1-to-v2 change log with sources
```

## How it was built

I wrote v1 for the thesis in 2025. For v2 I wrote the new prompt and the
research behind it. The v2 code was then built with Claude Code, from that
prompt document and its list of rules: the checks, the pipeline, the tests,
the evaluation script and the Streamlit view. Commits made that way are marked
as co-authored.

## Credits

Supervised by Dr. I.M. Zwetsloot (University of Amsterdam). The company
contact was Ellen Spithoven (De MKB Werkplaats), who also evaluated the
generated emails.

MIT licensed. The prompts name De MKB Werkplaats because they were written for
it; none of its data is included.
