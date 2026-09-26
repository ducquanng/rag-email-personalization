"""Tests for the parts of the pipeline that do not call the Azure API.

The two LLM calls are replaced by stubs, which is what makes the important
behaviour testable: that a challenge's email is written from that challenge's
rows only, and that an empty extraction does not produce an email built on
nothing.
"""

import os
import sys
from dataclasses import dataclass, field

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core  # noqa: E402


# --- Stubs -------------------------------------------------------------------
@dataclass
class FakeDoc:
    page_content: str
    metadata: dict = field(default_factory=dict)


@dataclass
class FakeResponse:
    content: str


class FakeChatModel:
    """Returns a canned reply per call and records what it was asked.

    `replies` is consumed in order; the last reply is reused once exhausted, so
    a test that only cares about the final email does not have to count calls.
    """

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return FakeResponse(reply)


class FailingChatModel:
    def invoke(self, messages):
        raise RuntimeError("simulated API failure")


class FakeVectorStore:
    """Returns the same k documents for any query, ignoring similarity.

    The point of the tests below is the exact-title filter that runs *after*
    retrieval, so the ranking itself is irrelevant here.
    """

    def __init__(self, docs):
        self.docs = docs

    def similarity_search(self, query, k=6):
        return self.docs[:k]


@pytest.fixture
def docs():
    return [
        FakeDoc("Challenge Name: Slimme Voorraad | Planning: februari", {"title": "Slimme Voorraad"}),
        FakeDoc("Challenge Name: Omzet Voorspellen | Planning: september", {"title": "Omzet Voorspellen"}),
    ]


# --- has_relevant_facts ------------------------------------------------------
@pytest.mark.parametrize("value", ["", "   ", "[]", '""'])
def test_empty_shapes_are_not_facts(value):
    assert core.has_relevant_facts(value) is False


def test_real_text_is_facts():
    assert core.has_relevant_facts("Start in februari, 10 weken.") is True


# --- extract_relevant_info ---------------------------------------------------
def test_extraction_drops_chunks_the_model_calls_irrelevant(docs):
    model = FakeChatModel(["Start in februari.", ""])
    used, combined = core.extract_relevant_info(docs, "Slimme Voorraad", model)
    assert [info["title"] for info in used] == ["Slimme Voorraad"]
    assert combined == "Start in februari."


def test_extraction_survives_a_failing_call(docs):
    used, combined = core.extract_relevant_info(docs, "Slimme Voorraad", FailingChatModel())
    assert used == []
    assert combined == ""


def test_extraction_sees_one_chunk_per_call(docs):
    model = FakeChatModel(["fact"])
    core.extract_relevant_info(docs, "Slimme Voorraad", model)
    assert len(model.calls) == len(docs)
    # Each call carries exactly one chunk, so one irrelevant chunk cannot
    # contaminate the facts extracted from another.
    assert docs[0].page_content in model.calls[0][1].content
    assert docs[1].page_content not in model.calls[0][1].content


# --- generate_cold_email -----------------------------------------------------
def test_email_is_written_only_from_the_requested_challenge(docs):
    model = FakeChatModel(["Start in februari.", "Subject: ...\n\nBeste Bakkerij"])
    email = core.generate_cold_email("Slimme Voorraad", "Bakkerij", FakeVectorStore(docs), model)
    assert email.startswith("Subject:")
    # The final call is the email call: its context must not mention the other
    # challenge that retrieval also returned.
    context = model.calls[-1][1].content
    assert "september" not in context


def test_unknown_challenge_returns_a_message_not_an_email(docs):
    model = FakeChatModel(["should never be called"])
    email = core.generate_cold_email("Bestaat Niet", "Bakkerij", FakeVectorStore(docs), model)
    assert "Geen exacte match" in email
    assert model.calls == []


def test_title_match_ignores_case_and_padding(docs):
    model = FakeChatModel(["fact", "Subject: x"])
    email = core.generate_cold_email("  slimme voorraad ", "Bakkerij", FakeVectorStore(docs), model)
    assert email == "Subject: x"


def test_no_email_when_extraction_finds_nothing(docs):
    model = FakeChatModel([""])
    email = core.generate_cold_email("Slimme Voorraad", "Bakkerij", FakeVectorStore(docs), model)
    assert "Geen relevante informatie" in email
    # One extraction call, and no email call on top of it.
    assert len(model.calls) == 1


def test_company_name_reaches_the_prompt(docs):
    model = FakeChatModel(["fact", "Subject: x"])
    core.generate_cold_email("Slimme Voorraad", "Bakkerij De Vries", FakeVectorStore(docs), model)
    assert "Bakkerij De Vries" in model.calls[-1][1].content


# --- Spreadsheet handling ----------------------------------------------------
@pytest.fixture
def sample_path():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), core.EXCEL_FILENAME)


def test_rows_become_one_document_each_with_the_title_as_metadata():
    df = pd.DataFrame(
        [{"Challenge Name": "A", "Description": "d"}, {"Challenge Name": "B", "Description": "e"}]
    )
    documents = core.rows_to_documents(df)
    assert len(documents) == 2
    text, metadata = documents[0]
    assert "Challenge Name: A" in text and "Description: d" in text
    assert metadata["title"] == "A"


def test_chunks_inherit_their_row_metadata():
    long_text = "Description: " + ("x " * 1500)
    chunks, metadatas = core.get_text_chunks([(long_text, {"title": "A"})])
    assert len(chunks) > 1, "text longer than the chunk size should split"
    assert all(metadata["title"] == "A" for metadata in metadatas)


def test_hash_tracks_content_not_filename(tmp_path):
    first, second = tmp_path / "a.bin", tmp_path / "b.bin"
    first.write_bytes(b"same"), second.write_bytes(b"same")
    assert core.get_excel_hash(str(first)) == core.get_excel_hash(str(second))
    second.write_bytes(b"different")
    assert core.get_excel_hash(str(first)) != core.get_excel_hash(str(second))


def test_sample_spreadsheet_has_the_columns_the_pipeline_reads(sample_path):
    df = pd.read_excel(sample_path)
    assert core.TITLE_COLUMN in df.columns
    assert not df.empty


def test_list_challenges_matches_the_sample_titles(sample_path):
    names = core.list_challenges(sample_path)
    assert "Slimme Voorraad" in names
    assert len(names) == len(set(names)), "duplicate titles would make the dropdown ambiguous"


def test_every_sample_challenge_can_be_selected_and_generated(sample_path, monkeypatch):
    """Dropdown value -> exact-title filter must hold for every sample row."""
    df = pd.read_excel(sample_path).fillna("")
    chunks, metadatas = core.get_text_chunks(core.rows_to_documents(df))
    docs = [FakeDoc(text, metadata) for text, metadata in zip(chunks, metadatas, strict=True)]
    # The stub ignores similarity, so k is raised to cover every chunk: this
    # test is about the title filter, not about retrieval depth.
    monkeypatch.setattr(core, "RETRIEVAL_K", len(docs))
    for name in core.list_challenges(sample_path):
        model = FakeChatModel(["fact", "Subject: x"])
        email = core.generate_cold_email(name, "Testbedrijf", FakeVectorStore(docs), model)
        assert email == "Subject: x", name


# --- Credentials -------------------------------------------------------------
def test_missing_credentials_raise_a_readable_error(monkeypatch):
    monkeypatch.delenv("AZURE_AI_ENDPOINT", raising=False)
    monkeypatch.delenv("AZURE_AI_KEY", raising=False)
    with pytest.raises(ValueError, match="AZURE_AI_ENDPOINT"):
        core.get_credentials()


def test_credentials_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("AZURE_AI_ENDPOINT", "https://example.invalid")
    monkeypatch.setenv("AZURE_AI_KEY", "not-a-real-key")
    assert core.get_credentials() == ("https://example.invalid", "not-a-real-key")
