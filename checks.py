"""Code checks for a drafted outreach email.

The v2 prompt asks the model to check its own work, but a model that says it
followed a rule has not proven it. Every rule that can be tested mechanically
is tested here instead, and a draft is shown to the reviewer next to the list
of rules it breaks. The checks need no API call, so they run in the tests and
in CI.

Each check returns a list of Problem(check, detail); an empty list means the
draft passed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import NamedTuple


class Problem(NamedTuple):
    check: str
    detail: str


@dataclass
class Context:
    """What the checks need to know about the request that produced a draft."""

    company_name: str
    signature: str
    opt_out: str
    sources_text: str  # every input the model saw; numbers must come from here
    formality: str = "u"
    sequence_step: int = 1
    max_words: int = 110
    include_link: bool = False
    offer_is_about_ai: bool = False
    contact_first_name: str = ""
    proper_nouns: set[str] = field(default_factory=set)  # words allowed a capital in the subject
    source_ids: set[str] = field(default_factory=set)


# Names, in the order the reviewer sees them.
CHECKS = [
    "schema",
    "placeholders",
    "banned_phrases",
    "length",
    "formality",
    "links",
    "unsourced_numbers",
    "exclamation_marks",
    "dashes",
    "markdown",
    "subject",
    "single_cta",
    "opening",
    "company_name",
    "signature_and_opt_out",
    "source_ids",
]

# The prompt's "Avoid" list plus the English versions it mentions. Each entry
# matches at the start of a word, so "boost" also catches "boosten".
BANNED_PHRASES = [
    "ik hoop dat deze e-mail",
    "ik hoop dat deze mail",
    "hope this email finds you",
    "graag stel ik mij",
    "graag stel ik me",
    "ik kwam uw bedrijf tegen",
    "ik kwam je bedrijf tegen",
    "i came across",
    "in de huidige snel veranderende wereld",
    "naar een hoger niveau",
    "to the next level",
    "boost",
    "ontgrendel",
    "unlock",
    "delve",
    "game-changer",
    "gamechanger",
    "baanbrekend",
    "unieke kans",
    "mis deze kans niet",
    "innovatie met impact",
    "synergie",
    "even opvolgen",
    "just checking in",
]

PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{\{?[^}]*\}\}?|<[a-z_ ]+>|\bX{3,}\b|indien beschikbaar|\bTBD\b", re.I)
LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:nl|com|org|eu|io|net)\b", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*|\d+(?:[.,]\d+)?")
U_FORMS = re.compile(r"\b(?:u|uw)\b", re.I)
JE_FORMS = re.compile(r"\b(?:je|jij|jou|jouw)\b", re.I)
MARKDOWN = re.compile(r"\*\*|__|^\s*#{1,6}\s|^\s*[-*•]\s|^\s*\d+[.)]\s", re.M)


# --- Splitting a body into its parts ------------------------------------------
def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def split_body(body: str, ctx: Context) -> tuple[str, str]:
    """Return (greeting, text): the body minus its signature and opt-out line.

    The prompt defines the body as greeting, text, signature and opt-out,
    separated by blank lines, and word counts and style rules apply to the text
    only. The signature and opt-out are fixed strings from the sender profile,
    so they are cut off by matching them, not by guessing.
    """
    text = body.strip()
    for tail in (ctx.opt_out, ctx.signature):
        tail = tail.strip()
        if tail and text.endswith(tail):
            text = text[: -len(tail)].rstrip()
        elif tail and _normalise(tail) in _normalise(text):
            # Same words, different line breaks: cut from where it starts.
            first_line = tail.splitlines()[0].strip()
            cut = text.rfind(first_line)
            if cut != -1:
                text = text[:cut].rstrip()

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    greeting = ""
    if paragraphs and "\n" not in paragraphs[0] and paragraphs[0].endswith(","):
        greeting = paragraphs.pop(0)
    elif paragraphs and paragraphs[0].split("\n")[0].rstrip().endswith(","):
        # Greeting followed by text without a blank line in between.
        greeting, _, rest = paragraphs[0].partition("\n")
        paragraphs[0] = rest.strip()
    return greeting.strip(), "\n\n".join(paragraphs)


def count_words(text: str) -> int:
    return len(WORD.findall(text))


# --- Individual checks ----------------------------------------------------------
def check_placeholders(subject: str, body: str) -> list[Problem]:
    found = PLACEHOLDER.findall(subject + "\n" + body)
    return [Problem("placeholders", f"placeholder left in: {match!r}") for match in found]


def check_banned_phrases(subject: str, text: str, ctx: Context) -> list[Problem]:
    lowered = (subject + "\n" + text).lower()
    problems = [
        Problem("banned_phrases", f"banned phrase: {phrase!r}")
        for phrase in BANNED_PHRASES
        if re.search(r"(?<!\w)" + re.escape(phrase), lowered)
    ]
    if not ctx.offer_is_about_ai and re.search(r"\bAI\b", subject + "\n" + text):
        problems.append(Problem("banned_phrases", "mentions 'AI' but the offer is not about AI"))
    return problems


def check_length(text: str, ctx: Context) -> list[Problem]:
    words = count_words(text)
    if ctx.sequence_step == 1:
        low, high = 50, min(110, ctx.max_words)
    else:
        low, high = 30, 70
    if low <= words <= high:
        return []
    return [Problem("length", f"{words} words; step {ctx.sequence_step} allows {low}-{high}")]


def check_formality(greeting: str, text: str, ctx: Context) -> list[Problem]:
    """One form of address throughout, and u/uw in lower case.

    The signature and opt-out are excluded: they are fixed text, written to be
    neutral, and the reviewer cannot change them per email.
    """
    content = greeting + "\n" + text
    problems = []
    if ctx.formality == "u" and (hits := JE_FORMS.findall(content)):
        problems.append(Problem("formality", f"formality is 'u' but the text uses {sorted(set(hits))}"))
    if ctx.formality == "je" and (hits := U_FORMS.findall(content)):
        problems.append(Problem("formality", f"formality is 'je' but the text uses {sorted(set(hits))}"))
    if ctx.formality == "u":
        for match in re.finditer(r"\b(?:U|Uw)\b", content):
            before = content[: match.start()].rstrip(" \t")
            if before and before[-1] not in ".?!:\n":
                problems.append(Problem("formality", f"'{match.group()}' should be lower case mid-sentence"))
                break
    return problems


def check_links(text: str, ctx: Context) -> list[Problem]:
    if ctx.sequence_step != 1 or ctx.include_link:
        return []
    return [Problem("links", f"link in a first email: {m.group()!r}") for m in LINK.finditer(text)]


def check_unsourced_numbers(subject: str, text: str, ctx: Context) -> list[Problem]:
    """Every number or year in the email must appear somewhere in the inputs.

    This is the check that would have caught the thesis's wrong year. It cannot
    tell whether a number is used correctly, only that it was not made up.
    """
    known = set(NUMBER.findall(ctx.sources_text))
    return [
        Problem("unsourced_numbers", f"{number} is not in any input")
        for number in dict.fromkeys(NUMBER.findall(subject + "\n" + text))
        if number not in known
    ]


def check_punctuation(subject: str, text: str) -> list[Problem]:
    content = subject + "\n" + text
    problems = []
    if "!" in content:
        problems.append(Problem("exclamation_marks", "contains an exclamation mark"))
    if "—" in content or " – " in content:
        problems.append(Problem("dashes", "contains an em dash or a spaced en dash"))
    if MARKDOWN.search(content):
        problems.append(Problem("markdown", "contains markdown (bold, heading or list)"))
    return problems


def check_subject(subject: str, ctx: Context) -> list[Problem]:
    subject = subject.strip()
    if ctx.sequence_step > 1:
        return [] if not subject else [Problem("subject", "follow-ups in the same thread have no subject")]
    if not subject:
        return [Problem("subject", "first email has no subject")]
    problems = []
    words = subject.split()
    if not 2 <= len(words) <= 5:
        problems.append(Problem("subject", f"{len(words)} words; allowed 2-5"))
    if re.search(r"[^\w\s'’&-]", subject) or re.search(r"\d", subject):
        problems.append(Problem("subject", "contains punctuation, a number or an emoji"))
    if not words[0][:1].isupper():
        problems.append(Problem("subject", "first word is not capitalised"))
    allowed = {w.lower() for w in ctx.proper_nouns}
    title_cased = [w for w in words[1:] if w[:1].isupper() and w.lower() not in allowed]
    if title_cased:
        problems.append(Problem("subject", f"not sentence case: {title_cased}"))
    if ctx.contact_first_name and re.search(rf"\b{re.escape(ctx.contact_first_name)}\b", subject, re.I):
        problems.append(Problem("subject", "contains the contact's first name"))
    return problems


def check_single_cta(text: str) -> list[Problem]:
    """Exactly one question, in the last paragraph.

    A question earlier in the email is either a second call to action or a
    rhetorical opener, and the prompt rules out both.
    """
    questions = text.count("?")
    if questions != 1:
        return [Problem("single_cta", f"{questions} questions; expected exactly one call to action")]
    last_paragraph = text.strip().split("\n\n")[-1]
    if "?" not in last_paragraph:
        return [Problem("single_cta", "the question is not in the closing paragraph")]
    return []


def check_opening(text: str) -> list[Problem]:
    first_sentence = re.split(r"(?<=[.?!])\s", text.strip(), maxsplit=1)[0]
    problems = []
    if re.match(r"(?i)ik\b", first_sentence):
        problems.append(Problem("opening", "opens with 'Ik'"))
    if first_sentence.endswith("?"):
        problems.append(Problem("opening", "opens with a question"))
    return problems


def check_company_name(subject: str, text: str, ctx: Context) -> list[Problem]:
    if ctx.sequence_step != 1 or not ctx.company_name:
        return []
    content = subject + "\n" + text
    if ctx.company_name in content:
        return []
    if ctx.company_name.lower() in content.lower():
        return [Problem("company_name", f"company name not spelled exactly as {ctx.company_name!r}")]
    return [Problem("company_name", f"{ctx.company_name!r} does not appear in the email")]


def check_signature_and_opt_out(body: str, ctx: Context) -> list[Problem]:
    problems = []
    if _normalise(ctx.signature) not in _normalise(body):
        problems.append(Problem("signature_and_opt_out", "signature block missing or changed"))
    if not _normalise(body).endswith(_normalise(ctx.opt_out)):
        problems.append(Problem("signature_and_opt_out", "body does not end with the opt-out line"))
    return problems


# --- Whole emails and whole model responses -------------------------------------
def check_email(email: dict, ctx: Context) -> list[Problem]:
    """Run every text check on one email ({"subject": ..., "body": ...})."""
    subject = email.get("subject") or ""
    body = email.get("body") or ""
    greeting, text = split_body(body, ctx)
    return [
        *check_placeholders(subject, body),
        *check_banned_phrases(subject, text, ctx),
        *check_length(text, ctx),
        *check_formality(greeting, text, ctx),
        *check_links(text, ctx),
        *check_unsourced_numbers(subject, text, ctx),
        *check_punctuation(subject, text),
        *check_subject(subject, ctx),
        *check_single_cta(text),
        *check_opening(text),
        *check_company_name(subject, text, ctx),
        *check_signature_and_opt_out(body, ctx),
    ]


SELF_CHECK_KEYS = [
    "grounded",
    "no_placeholders",
    "length_ok",
    "single_cta",
    "formality_consistent",
    "banned_phrases_absent",
]


def check_schema(result: dict) -> list[Problem]:
    """The JSON has the shape the prompt asks for."""
    problems = []

    def bad(detail):
        problems.append(Problem("schema", detail))

    if result.get("status") not in ("ok", "needs_input"):
        bad(f"status is {result.get('status')!r}")
    if result.get("formality") not in ("u", "je"):
        bad(f"formality is {result.get('formality')!r}")
    for key in ("emails", "personalization_used", "facts_used", "missing_info", "warnings"):
        if not isinstance(result.get(key), list):
            bad(f"{key} is missing or not a list")
    for email in result.get("emails") or []:
        if not isinstance(email, dict):
            bad("an email is not an object")
            continue
        for key, kind in (("sequence_step", int), ("subject", str), ("body", str), ("word_count", int)):
            if not isinstance(email.get(key), kind):
                bad(f"email.{key} is missing or not {kind.__name__}")
    self_check = result.get("self_check")
    if not isinstance(self_check, dict) or any(
        not isinstance(self_check.get(k), bool) for k in SELF_CHECK_KEYS
    ):
        bad("self_check is missing or incomplete")

    if result.get("status") == "ok" and not result.get("emails"):
        bad("status is ok but there is no email")
    if result.get("status") == "needs_input":
        if result.get("emails"):
            bad("status is needs_input but an email was written anyway")
        if not result.get("missing_info"):
            bad("status is needs_input but missing_info is empty")
    return problems


def check_source_ids(result: dict, ctx: Context) -> list[Problem]:
    """Every logged fact points at an input that exists."""
    return [
        Problem("source_ids", f"fact {fact.get('claim')!r} cites unknown source {fact.get('source_id')!r}")
        for fact in result.get("facts_used") or []
        if isinstance(fact, dict) and fact.get("source_id") not in ctx.source_ids
    ]


def check_result(result: dict, ctx: Context) -> list[Problem]:
    """All checks for one parsed v2 response."""
    problems = check_schema(result)
    if problems and not isinstance(result.get("emails"), list):
        return problems
    problems += check_source_ids(result, ctx)
    for email in result.get("emails") or []:
        if isinstance(email, dict):
            step = email.get("sequence_step")
            email_ctx = replace(ctx, sequence_step=step) if isinstance(step, int) else ctx
            problems += check_email(email, email_ctx)
    return problems
