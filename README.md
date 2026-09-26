# RAG email personalisation

A retrieval-augmented generation pipeline that drafts Dutch cold-email
invitations for SMEs, grounded in a spreadsheet of innovation challenges.
Built as my bachelor's thesis project (BSc Business Analytics, University of
Amsterdam, 2025) with **De MKB Werkplaats**, and delivered to them as a local
Streamlit tool.

The written thesis is in [`docs/`](docs/).

## The problem

De MKB Werkplaats connects Dutch SMEs with student teams from vocational (MBO),
applied (HBO) and academic (WO) institutions. Account managers recruited SMEs by
writing each invitation by hand: slow per email, and generic enough that fewer
than 6% of recipients opened and responded.

Two constraints shaped the design, both set by the account managers:

- **Nothing is sent automatically.** The tool produces a draft; a human reads it
  and sends it. That rules out an agent and rules in a single-screen drafting aid.
- **No invented facts.** An invitation that promises a challenge that does not
  exist costs more than a slow email. Every factual claim in a draft has to come
  from the challenge spreadsheet.

## How it works

```
Excel row ──► "Column: value | ..." ──► chunk ──► embed ──► FAISS index
                                                              │
challenge name ─────────────────────────► similarity search ◄──┘
                                                 │
                                    exact-title filter          ← drops other challenges
                                                 │
                              LLM call 1: extract facts per chunk
                                                 │
                              LLM call 2: write the email (AIDA)
                                                 │
                                       draft for review
```

Each spreadsheet row (topic, challenge name, knowledge institution,
description, key features, past examples, planning) becomes one document with
its column labels kept in the text, so the model sees `Planning: startmoment
februari` rather than a bare date. Rows are chunked at 1,000 characters with
100 of overlap and embedded with `text-embedding-ada-002` into a local FAISS
index; generation uses GPT-4 on Azure OpenAI, orchestrated with LangChain.

Three design decisions are worth naming, because they are where the accuracy
requirement actually bites:

**Retrieval is filtered, not just ranked.** Challenge titles are short and
similar to one another, so nearest-neighbour search alone regularly puts a
different challenge in the top results. After the search, documents whose title
metadata does not match the requested challenge exactly are discarded. This
trades recall for a guarantee: the facts in the draft belong to the challenge
that was asked for. When the filter leaves nothing, the tool says so instead of
writing an email.

**Facts are extracted before they are used.** A first LLM call runs per chunk
and returns only the facts belonging to the requested challenge, in Dutch, or an
empty string. The email is written from the concatenation of those answers, so a
chunk that survived retrieval but is about something else contributes nothing.
It costs one call per chunk and is the reason a draft can be checked against the
spreadsheet line by line.

**The index is cached against a hash of the spreadsheet.** Re-embedding every
row on each run would be an API call per chunk for data that rarely changes. The
MD5 of the source file is stored next to the index; a mismatch triggers a
rebuild. Without it, edits to the spreadsheet would silently never reach the
generated emails.

The generation prompt (in [`prompts.py`](prompts.py)) structures the email as
AIDA — attention, interest, desire, action — because that is the structure the
account managers' own best-performing emails already followed. It states the
low-effort, no-cost framing SMEs care about, and instructs the model to use past
challenge examples from the retrieved context and not to invent them.

## Evaluation and what it showed

There is no ground truth for "persuasive", so the drafts were scored by a
domain expert. Emails for five challenges from different domains were generated
in one session, on one prompt version, and rated by a De MKB Werkplaats account
manager on a 5-point scale across a rubric of three sections: content quality
(relevance, clarity, structure, value proposition, call to action), suitability
(Dutch grammar, tone, formality, register) and personalisation & engagement
(industry references, warmth, whether it reads as generic). Free-text comments
from each round drove the next prompt revision. To check retrieval separately,
the pipeline was made to print the extracted facts before writing, so a missing
detail could be traced to retrieval rather than to generation.

Drafts scored well on relevance and structure, and a draft arrives in under 20
seconds against roughly five and a half minutes to write one by hand. The
finding that mattered for deployment was a negative one: **the same inputs do
not give the same email twice.** Stochastic decoding varies wording, emphasis
and formatting between runs, so the tool cannot be treated as a template engine
and every draft needs a human pass. That is why it ships as a drafting aid with
a review step rather than as automated outreach.

## Limitations

- **One evaluator.** Persuasiveness was rated by a single account manager on a
  small sample, with no input from the SMEs receiving the emails and no
  open-rate or reply-rate measurement. It establishes that the drafts are usable,
  not that they outperform hand-written ones.
- **Non-deterministic output**, as above.
- **Personalisation is shallow.** Only the SME's name and industry reach the
  prompt. Richer company profiles or past engagement history would need a much
  larger knowledge base, and matching an SME to the *right* challenge is still a
  manual judgement.
- **The exact-title filter is strict by design.** A challenge whose row is not
  among the retrieved neighbours yields no email at all rather than a wrong one.
  The UI therefore offers a dropdown of titles read from the spreadsheet instead
  of a free-text field.
- **Alpha-stage proof of concept.** It runs locally, reads a spreadsheet, and is
  not integrated with the CRM (Pipedrive) that holds the SME records.

## Running it

The challenge spreadsheet used in the thesis is De MKB Werkplaats' own data and
is not published here. `data/sample_challenges.xlsx` holds six **invented**
challenges with the same seven columns so the pipeline can be run end to end;
regenerate or extend it with `python scripts/make_sample_data.py`.

An Azure OpenAI resource with a `gpt-4` and a `text-embedding-ada-002`
deployment is required.

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then fill in endpoint and key
streamlit run interface.py    # http://localhost:8501
```

Pick a challenge, type a company name, and press **Generate email**. The first
run builds the FAISS index (one embedding call per chunk); later runs reuse it
until the spreadsheet changes. Drafts are shown for review and can be
downloaded; nothing is ever sent.

Tests and linting:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

The 21 tests stub both LLM calls, so they cover the behaviour that does not need
an API key: that an email is written from the requested challenge's rows only,
that an unknown title or an empty extraction produces a message rather than an
email built on nothing, that chunks keep their row's metadata, and that a
failing extraction call degrades instead of crashing.

## Layout

```
core.py                     retrieval, extraction, generation, index caching
prompts.py                  the two system prompts
interface.py                Streamlit UI (dropdown, company field, review pane)
data/sample_challenges.xlsx synthetic stand-in for the client spreadsheet
scripts/make_sample_data.py regenerates it
tests/test_core.py          21 tests, both LLM calls stubbed
docs/                       the thesis
```

Dependencies are pinned exactly: this project's LangChain imports moved between
packages once already, and an unpinned stack breaks without a code change.

## Credits

Supervised by Dr. I.M. Zwetsloot (University of Amsterdam); company contact
Ellen Spithoven (De MKB Werkplaats), who also evaluated the generated emails.

MIT licensed. The prompts reference De MKB Werkplaats by name because they were
written for that organisation; the client's challenge data is not included.
