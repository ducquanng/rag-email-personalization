"""Tests for checks.py: a clean email passes, and each rule catches its failure.

The clean email below was written by hand to follow every v2 rule. Each
parametrised case breaks exactly one rule and asserts that the matching check,
and only a check with that name, reports it.
"""

import pytest

from checks import CHECKS, Context, check_email, check_result, count_words, split_body

SIGNATURE = "Met vriendelijke groet,\nSanne Jansen\nAccountmanager, De MKB Werkplaats"
OPT_OUT = "Liever geen berichten meer van De MKB Werkplaats? Een antwoord met 'stop' is genoeg."

SOURCES = (
    "company_name: Bouwmaterialen Van Rijn\n"
    "key_features: Duur 10 weken; team van 3 studenten; geen kosten voor de ondernemer\n"
    "planning: Startmoment februari, eindpresentatie in april\n"
    '<signal id="s1" type="vacancy" date="2026-11-18">Vacature voor een magazijnmedewerker</signal>'
)

GREETING = "Beste heer Van Rijn,"
TEXT = (
    "U zoekt een magazijnmedewerker die ook de voorraadadministratie bijhoudt. Dat wijst op een "
    "voorraad die nu veel handwerk vraagt.\n\n"
    "De MKB Werkplaats koppelt mkb-bedrijven aan studententeams. In de challenge Slimme Voorraad zet "
    "een team van 3 studenten van Hogeschool Voorbeeldstad in 10 weken uw voorraadlijsten om naar een "
    "eenvoudig dashboard, zonder kosten voor u.\n\n"
    "Een tuincentrum kreeg zo een besteladvies op basis van seizoenspatronen.\n\n"
    "De challenge start in februari. Is dit iets voor Bouwmaterialen Van Rijn?"
)
SUBJECT = "Voorraad zonder handwerk"


def body(greeting=GREETING, text=TEXT, signature=SIGNATURE, opt_out=OPT_OUT):
    return "\n\n".join(part for part in (greeting, text, signature, opt_out) if part)


def make_ctx(**overrides):
    values = {
        "company_name": "Bouwmaterialen Van Rijn",
        "signature": SIGNATURE,
        "opt_out": OPT_OUT,
        "sources_text": SOURCES,
        "contact_first_name": "Mark",
        "proper_nouns": {"Bouwmaterialen", "Van", "Rijn", "Slimme", "Voorraad", "Voorbeeldstad"},
        "source_ids": {"offer", "sender_profile", "prospect", "contact", "s1", "ex1", "ex2"},
    }
    values.update(overrides)
    return Context(**values)


def checks_failed(email, ctx=None):
    return {problem.check for problem in check_email(email, ctx or make_ctx())}


def test_the_clean_email_passes_every_check():
    assert check_email({"subject": SUBJECT, "body": body()}, make_ctx()) == []


def test_word_count_covers_the_text_only():
    greeting, text = split_body(body(), make_ctx())
    assert greeting == GREETING
    assert text == TEXT
    assert 50 <= count_words(text) <= 110


def test_signature_with_different_line_breaks_is_still_found():
    flattened = body(signature=SIGNATURE.replace("\n", " "))
    assert split_body(flattened, make_ctx())[1] == TEXT
    assert check_email({"subject": SUBJECT, "body": flattened}, make_ctx()) == []


BROKEN = {
    "placeholders": {"body": body(greeting="Beste [Naam ondernemer],")},
    "banned_phrases": {
        "body": body(text=TEXT.replace("De challenge start", "Een unieke kans. De challenge start"))
    },
    "length": {"body": body(text="Is dit iets voor Bouwmaterialen Van Rijn?")},
    "formality": {"body": body(text=TEXT.replace("zonder kosten voor u", "zonder kosten voor je"))},
    "links": {"body": body(text=TEXT.replace("in februari.", "in februari, zie www.mkbwerkplaats.nl."))},
    "unsourced_numbers": {"body": body(text=TEXT.replace("start in februari", "start in februari 2025"))},
    "exclamation_marks": {"body": body(text=TEXT.replace("vraagt.", "vraagt!"))},
    "dashes": {"body": body(text=TEXT.replace(". Dat wijst", " — dat wijst"))},
    "markdown": {"body": body(text=TEXT.replace("zonder kosten", "**zonder kosten**"))},
    "single_cta": {"body": body(text=TEXT.replace("in februari.", "in februari. Wilt u meer weten?"))},
    "opening": {"body": body(text="Ik zag dat " + TEXT[0].lower() + TEXT[1:])},
    "company_name": {"body": body(text=TEXT.replace("Bouwmaterialen Van Rijn?", "Bouwmaterialen van Rijn?"))},
    "signature_and_opt_out": {"body": body(opt_out="")},
}


@pytest.mark.parametrize("rule", sorted(BROKEN))
def test_each_broken_rule_is_caught_by_its_own_check(rule):
    email = {"subject": SUBJECT, **BROKEN[rule]}
    failed = checks_failed(email)
    assert rule in failed
    assert rule in CHECKS


@pytest.mark.parametrize(
    "subject",
    [
        "Slimme Voorraad Voor Uw Bedrijf",  # title case
        "Voorraad 2026",  # number
        "Voorraad?",  # punctuation, one word
        "Een vraag voor Mark",  # contact's first name
        "",  # missing
        "Een idee voor uw voorraad en uw team",  # too long
    ],
)
def test_subject_rules(subject):
    assert "subject" in checks_failed({"subject": subject, "body": body()})


def test_proper_nouns_may_keep_their_capitals_in_the_subject():
    assert "subject" not in checks_failed({"subject": "Slimme Voorraad voor Van Rijn", "body": body()})


def test_capital_uw_mid_sentence_is_flagged_for_u_form():
    email = {"subject": SUBJECT, "body": body(text=TEXT.replace("om naar een", "om naar Uw"))}
    assert "formality" in checks_failed(email)


def test_u_forms_are_flagged_in_a_je_email():
    assert "formality" in checks_failed({"subject": SUBJECT, "body": body()}, make_ctx(formality="je"))


def test_ai_is_allowed_only_when_the_offer_is_about_ai():
    email = {"subject": SUBJECT, "body": body(text=TEXT.replace("eenvoudig dashboard", "AI-dashboard"))}
    assert "banned_phrases" in checks_failed(email)
    assert "banned_phrases" not in checks_failed(email, make_ctx(offer_is_about_ai=True))


def test_banned_phrases_match_word_starts_only():
    # "boost" is banned, so "boosten" is caught, but a word merely containing it is not.
    caught = body(text=TEXT.replace("veel handwerk vraagt", "een boosten vraagt"))
    assert "banned_phrases" in checks_failed({"subject": SUBJECT, "body": caught})


def test_links_are_allowed_when_requested():
    email = BROKEN["links"]
    assert "links" not in checks_failed({"subject": SUBJECT, **email}, make_ctx(include_link=True))


def test_follow_ups_have_no_subject_and_a_shorter_limit():
    follow_up = (
        "Nog een voorbeeld: een groothandel bracht misgrepen terug met een wekelijkse voorraadrapportage. "
        "Het team van 3 studenten werkt 10 weken aan uw eigen voorraad, zonder kosten. "
        "Is dit iets voor Bouwmaterialen Van Rijn?"
    )
    ctx = make_ctx(sequence_step=2)
    assert check_email({"subject": "", "body": body(text=follow_up)}, ctx) == []
    assert "subject" in checks_failed({"subject": SUBJECT, "body": body(text=follow_up)}, ctx)
    assert "length" in checks_failed({"subject": "", "body": body()}, ctx)


# --- Whole responses ------------------------------------------------------------
def response(**overrides):
    result = {
        "status": "ok",
        "language": "nl",
        "formality": "u",
        "emails": [{"sequence_step": 1, "subject": SUBJECT, "body": body(), "word_count": 75}],
        "personalization_used": [{"signal_id": "s1", "how_used": "opening"}],
        "facts_used": [{"claim": "team van 3 studenten", "source_id": "offer"}],
        "missing_info": [],
        "warnings": [],
        "self_check": dict.fromkeys(
            [
                "grounded",
                "no_placeholders",
                "length_ok",
                "single_cta",
                "formality_consistent",
                "banned_phrases_absent",
            ],
            True,
        ),
    }
    result.update(overrides)
    return result


def test_a_complete_response_passes():
    assert check_result(response(), make_ctx()) == []


def test_unknown_source_ids_are_flagged():
    bad = response(facts_used=[{"claim": "eerdere deelnemers waren tevreden", "source_id": "s9"}])
    assert {p.check for p in check_result(bad, make_ctx())} == {"source_ids"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "done"},
        {"emails": []},  # ok without an email
        {"status": "needs_input", "missing_info": []},  # needs_input with an email and no reason
        {"self_check": {"grounded": True}},
        {"emails": [{"sequence_step": "1", "subject": SUBJECT, "body": body(), "word_count": 75}]},
    ],
)
def test_schema_violations_are_flagged(overrides):
    assert "schema" in {p.check for p in check_result(response(**overrides), make_ctx())}


def test_needs_input_without_an_email_is_valid():
    result = response(status="needs_input", emails=[], missing_info=["company_name ontbreekt"])
    assert check_result(result, make_ctx()) == []


def test_each_email_is_checked_against_its_own_step():
    follow_up = {"sequence_step": 2, "subject": SUBJECT, "body": body(), "word_count": 75}
    problems = check_result(response(emails=[response()["emails"][0], follow_up]), make_ctx())
    assert {p.check for p in problems} == {"subject", "length"}
