"""The evaluation script runs end to end with a stubbed model.

This does not test either prompt; it tests that the harness feeds both
versions the same row, judges both with the same checks and writes a report.
"""

import json
import sys
from pathlib import Path

from fakes import FakeResponse
from test_outreach import good_reply

import core
import prompts
from prompt_v2 import SYSTEM_PROMPT_V2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evaluate  # noqa: E402

V1_EMAIL = (
    "**Onderwerp:** Innoveer Met Onze Challenge!\n\n"
    "Beste [Naam],\n\n"
    "Wij nodigen u uit. Meer op www.mkbwerkplaats.nl"
)


class RoutingModel:
    """Answers each call according to which system prompt it carries."""

    def __init__(self):
        self.calls = []

    def invoke(self, messages):
        system = messages[0].content
        self.calls.append(system)
        if system == SYSTEM_PROMPT_V2:
            return FakeResponse(good_reply())
        if system == prompts.EXTRACTION_SYSTEM_PROMPT:
            return FakeResponse("Duur 10 weken.")
        return FakeResponse(V1_EMAIL)


def test_v1_subject_line_is_split_off():
    email = evaluate.split_v1_email(V1_EMAIL)
    assert email["subject"] == "Innoveer Met Onze Challenge!"
    assert email["body"].startswith("Beste [Naam],")


def test_the_harness_writes_a_report(tmp_path, monkeypatch):
    model = RoutingModel()
    monkeypatch.setattr(core, "make_chat_model", lambda: model)
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["evaluate.py", "--only", "p01"])

    evaluate.main()

    record = json.loads((tmp_path / "eval_outputs.json").read_text())["records"][0]
    assert record["v2"]["failed"] == []
    assert {"placeholders", "links", "subject", "exclamation_marks"} <= set(record["v1"]["failed"])
    assert SYSTEM_PROMPT_V2 in model.calls and prompts.EMAIL_SYSTEM_PROMPT in model.calls
    report = (tmp_path / "eval.md").read_text()
    assert "| Drafts that pass every check | 0 / 1 | 1 / 1 |" in report
