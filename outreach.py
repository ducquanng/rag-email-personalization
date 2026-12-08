"""Prompt v2: tagged inputs in, JSON out, every draft checked in code.

v1 (core.generate_cold_email) found the challenge by vector search, extracted
facts from it with one LLM call and wrote free text with a second. v2 changes
what goes in and what comes out:

    challenge row ─┐
    prospect, contact, signals ─┼─► tagged user message ─► LLM ─► JSON ─► checks.py ─► reviewer
    sender profile, settings ───┘

The challenge row is read directly by its exact title. The vector search in v1
existed to find that row, and the exact-title filter after it already made the
answer deterministic, so for a known title a direct lookup gives the same facts
without an embedding call. Retrieval returns when there is a real search
problem to solve, such as picking the best example from many past projects
(see the README, "What waits").
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from datetime import date

import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage

from checks import Context, Problem, check_result
from prompt_v2 import SYSTEM_PROMPT_V2

SENDER_PATH = "data/sender_profile.json"
PROSPECTS_PATH = "data/sample_prospects.json"
TITLE_COLUMN = "Challenge Name"

DEFAULT_SETTINGS = {
    "language": "nl",
    "formality": "u",
    "cta_type": "interest",
    "sequence_step": 1,
    "max_words": 110,
    "include_link": False,
}


# --- Loading inputs --------------------------------------------------------------
def load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def read_challenge(excel_path: str, name: str) -> dict | None:
    """The spreadsheet row whose title matches `name` (case and padding ignored)."""
    df = pd.read_excel(excel_path).fillna("")
    wanted = name.strip().lower()
    for _, row in df.iterrows():
        if str(row[TITLE_COLUMN]).strip().lower() == wanted:
            return {column: str(value).strip() for column, value in row.items()}
    return None


def offer_from_row(row: dict) -> dict:
    """The <offer> fields, taken from one challenge row with their labels kept."""
    return {
        "challenge": row.get(TITLE_COLUMN, ""),
        "topic": row.get("Topic", ""),
        "knowledge_institution": row.get("Knowledge Institution", ""),
        "description": row.get("Description", ""),
        "key_features": row.get("Key Features", ""),
        "planning": row.get("Planning", ""),
    }


def examples_from_row(row: dict) -> list[dict]:
    """Past examples ("Challenge voorbeelden") as separate <doc> records.

    The spreadsheet keeps them in one cell separated by semicolons. Splitting
    them gives each its own id, so the model can cite the one example it uses
    and the check can confirm that id exists.
    """
    parts = [part.strip(" .") for part in row.get("Challenge voorbeelden", "").split(";")]
    return [
        {"id": f"ex{i}", "type": "past_example", "date": "", "text": part + "."}
        for i, part in enumerate((p for p in parts if p), start=1)
    ]


# --- Building the user message ----------------------------------------------------
def _esc(value) -> str:
    """Escape data so text inside it cannot close or open a tag."""
    return html.escape(str(value), quote=False)


def _fields(values: dict) -> str:
    return "\n".join(f"{key}: {_esc(value)}" for key, value in values.items() if value not in (None, ""))


def build_user_message(
    sender: dict,
    offer: dict,
    prospect: dict,
    contact: dict | None,
    signals: list[dict],
    docs: list[dict],
    settings: dict,
    previous_emails: list[dict] | None = None,
) -> str:
    """One tagged block per input, in the order the system prompt lists them."""
    sender_fields = {key: value for key, value in sender.items() if not key.startswith("_")}
    signal_lines = "\n".join(
        f'<signal id="{_esc(s["id"])}" type="{_esc(s.get("type", ""))}" date="{_esc(s.get("date", ""))}">'
        f"{_esc(s['text'])}</signal>"
        for s in signals
    )
    doc_lines = "\n".join(
        f'<doc id="{_esc(d["id"])}" type="{_esc(d.get("type", ""))}" date="{_esc(d.get("date", ""))}">'
        f"{_esc(d['text'])}</doc>"
        for d in docs
    )
    previous = "\n".join(
        f'<email step="{e["sequence_step"]}">\n{_esc(e.get("subject", ""))}\n\n{_esc(e["body"])}\n</email>'
        for e in previous_emails or []
    )
    settings_text = _fields({key: value for key, value in settings.items() if key != "previous_emails"})
    if previous:
        settings_text += f"\nprevious_emails:\n{previous}"

    sections = [
        ("sender_profile", _fields(sender_fields)),
        ("offer", _fields(offer)),
        ("prospect", _fields(prospect)),
        ("contact", _fields(contact or {})),
        ("signals", signal_lines),
        ("retrieved_context", doc_lines),
        ("settings", settings_text),
        ("style_examples", ""),
    ]
    return "\n\n".join(f"<{tag}>\n{body}\n</{tag}>" for tag, body in sections)


# --- Reading the reply ------------------------------------------------------------
def parse_json_reply(text: str) -> dict:
    """The JSON object in a model reply.

    The prompt asks for JSON only, but models sometimes wrap it in a code fence
    or add a sentence before it; both are tolerated. Anything else raises
    ValueError, which the caller reports as a failed schema check.
    """
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("reply contains no JSON object") from None
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError(f"reply is not valid JSON: {exc}") from None
    if not isinstance(parsed, dict):
        raise ValueError("reply is JSON but not an object")
    return parsed


# --- Drafting ---------------------------------------------------------------------
@dataclass
class Draft:
    result: dict | None  # the parsed JSON, or None if it could not be parsed
    problems: list[Problem]
    user_message: str
    raw_reply: str
    context: Context = field(repr=False)

    @property
    def emails(self) -> list[dict]:
        return (self.result or {}).get("emails") or []


def make_context(sender, offer, prospect, contact, signals, docs, settings, user_message) -> Context:
    """What checks.py needs to judge a draft for this request."""
    contact = contact or {}
    proper_nouns = set()
    for text in (
        prospect.get("company_name", ""),
        prospect.get("location", ""),
        offer.get("challenge", ""),
        offer.get("knowledge_institution", ""),
        sender.get("name", ""),
    ):
        proper_nouns.update(text.split())
    about_ai = re.search(r"\bAI\b|artifici[eë]le intelligentie", " ".join(offer.values()), re.I)
    return Context(
        company_name=prospect.get("company_name", ""),
        signature=sender.get("signature", ""),
        opt_out=sender.get("opt_out", ""),
        sources_text=user_message,
        formality=settings["formality"],
        sequence_step=settings["sequence_step"],
        max_words=settings["max_words"],
        include_link=settings["include_link"],
        offer_is_about_ai=bool(about_ai),
        contact_first_name=(contact.get("name") or "").split(" ")[0],
        proper_nouns=proper_nouns,
        source_ids={"offer", "sender_profile", "prospect", "contact"}
        | {s["id"] for s in signals}
        | {d["id"] for d in docs},
    )


def draft_email(
    chat_model,
    sender: dict,
    row: dict,
    prospect: dict,
    contact: dict | None = None,
    signals: list[dict] | None = None,
    settings: dict | None = None,
    previous_emails: list[dict] | None = None,
) -> Draft:
    """Write one email (or a needs_input answer) for one prospect, then check it."""
    settings = {**DEFAULT_SETTINGS, "today": date.today().isoformat(), **(settings or {})}
    signals = signals or []
    offer = offer_from_row(row)
    docs = examples_from_row(row)
    user_message = build_user_message(
        sender, offer, prospect, contact, signals, docs, settings, previous_emails
    )
    ctx = make_context(sender, offer, prospect, contact, signals, docs, settings, user_message)

    messages = [SystemMessage(content=SYSTEM_PROMPT_V2), HumanMessage(content=user_message)]
    raw = chat_model.invoke(messages).content
    try:
        result = parse_json_reply(raw)
    except ValueError as exc:
        return Draft(None, [Problem("schema", str(exc))], user_message, raw, ctx)
    return Draft(result, check_result(result, ctx), user_message, raw, ctx)
