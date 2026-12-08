"""Stand-ins for the LLM and the vector store, shared by the test modules.

They make the important behaviour testable without an API key: what each
pipeline sends to the model, and what it does with the reply.
"""

from dataclasses import dataclass, field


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
