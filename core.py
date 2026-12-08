"""Retrieval and generation logic for the MKB Werkplaats cold-email generator.

The pipeline is deliberately small and has four stages:

    Excel row  ->  chunk + embed  ->  FAISS  ->  retrieve  ->  extract  ->  write

`interface.py` is a thin Streamlit wrapper over the functions below; nothing in
this module knows about the UI, so the same functions can be driven from a
notebook or a script.

Credentials are read from the environment (see `.env.example`): an OpenAI key
if one is set, otherwise the Azure OpenAI endpoint and key the thesis used.
Nothing in this module writes credentials anywhere.
"""

from __future__ import annotations

import hashlib
import logging
import os

import pandas as pd
from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import AzureChatOpenAI, AzureOpenAIEmbeddings, ChatOpenAI, OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from prompts import EMAIL_SYSTEM_PROMPT, EXTRACTION_SYSTEM_PROMPT

load_dotenv()

logger = logging.getLogger(__name__)

# --- Configuration -----------------------------------------------------------
# The vector store is a local cache, not a source of truth: it is rebuilt from
# the Excel file whenever that file's hash changes (see load_or_create_vectorstore).
EMBEDDINGS_DIRECTORY = "./vstore"
VECTORSTORE_NAME = "mkb_challenge_store"
EXCEL_FILENAME = "data/sample_challenges.xlsx"

# Azure OpenAI deployment names as used in the thesis project.
CHAT_DEPLOYMENT = "gpt-4"
EMBEDDING_DEPLOYMENT = "text-embedding-ada-002"
API_VERSION = "2023-05-15"

# Used instead of Azure when OPENAI_API_KEY is set; both can be overridden in .env.
OPENAI_CHAT_MODEL = "gpt-4.1"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"

# One row of the spreadsheet is a few hundred characters, so these values keep a
# row in one or two chunks rather than scattering it across many.
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 100

# Number of nearest neighbours fetched before the exact-title filter is applied.
RETRIEVAL_K = 6

TITLE_COLUMN = "Challenge Name"


def use_openai() -> bool:
    """Whether to call OpenAI directly instead of Azure OpenAI.

    The thesis ran on the client's Azure resource. An OpenAI key is the easier
    way to run the project today, so it takes precedence when it is set.
    """
    return bool(os.getenv("OPENAI_API_KEY"))


def get_credentials() -> tuple[str, str]:
    """Return (endpoint, api_key), raising if either is missing.

    Failing here gives a readable error instead of an authentication error from
    inside the Azure client several calls later.
    """
    endpoint = os.getenv("AZURE_AI_ENDPOINT")
    api_key = os.getenv("AZURE_AI_KEY")
    if not endpoint or not api_key:
        raise ValueError(
            "AZURE_AI_ENDPOINT and AZURE_AI_KEY must be set; copy .env.example "
            "to .env and fill them in."
        )
    return endpoint, api_key


# --- Extraction --------------------------------------------------------------
def has_relevant_facts(extracted: str) -> bool:
    """Whether an extractor response carries anything usable.

    The extractor is instructed to return an empty string when a chunk is about
    a different challenge, and different model versions spell "nothing" in
    slightly different ways, so all three empty shapes are treated alike.
    """
    return extracted.strip() not in ["[]", '""', ""]


def extract_relevant_info(docs, question: str, chat_model, debug_mode: bool = False):
    """Reduce retrieved chunks to the facts that belong to `question`.

    This is the step that keeps the generator honest: the email is written from
    the returned text only, so a chunk about another challenge cannot leak into
    it even if retrieval returned one. Returns (used_sources, combined_text).
    """
    relevant_info_list = []
    for doc in docs:
        extraction_messages = [
            SystemMessage(content=EXTRACTION_SYSTEM_PROMPT),
            HumanMessage(content=f"Question: {question}\n\nArticle:\n{doc.page_content}"),
        ]
        try:
            extracted = chat_model.invoke(extraction_messages).content.strip()
        except Exception as exc:  # a single failed chunk should not fail the request
            logger.warning("Extraction failed for one chunk: %s", exc)
            continue

        title = doc.metadata.get("title", "No title")
        if debug_mode:
            if has_relevant_facts(extracted):
                logger.info("Extracted from %r:\n%s", title, extracted)
            else:
                logger.info("No useful info from %r", title)

        relevant_info_list.append(
            {
                "title": title,
                "url": doc.metadata.get("url", "No URL"),
                "extracted_facts": extracted,
            }
        )

    used_sources = [info for info in relevant_info_list if has_relevant_facts(info["extracted_facts"])]
    combined_text = "\n".join(info["extracted_facts"] for info in used_sources)
    return used_sources, combined_text


# --- Indexing ----------------------------------------------------------------
def get_text_chunks(texts_with_metadata):
    """Split each (text, metadata) pair into chunks, carrying metadata along.

    Every chunk keeps its row's metadata, which is what makes the exact-title
    filter in `generate_cold_email` possible.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks, metadatas = [], []
    for text, metadata in texts_with_metadata:
        for chunk in splitter.split_text(text):
            chunks.append(chunk)
            metadatas.append(metadata)
    return chunks, metadatas


def rows_to_documents(df: pd.DataFrame):
    """Flatten each spreadsheet row into one "Column: value | ..." document.

    Keeping the column names in the text means the extractor sees the labels
    ("Planning", "Challenge voorbeelden") and not just bare values.
    """
    return [
        (
            " | ".join(f"{col}: {row[col]}" for col in df.columns),
            {
                "title": row.get(TITLE_COLUMN, "No title"),
                "url": row.get("URL", "No URL"),
                "source": "MKB-challenge-data",
            },
        )
        for _, row in df.iterrows()
    ]


def _embeddings():
    if use_openai():
        return OpenAIEmbeddings(model=os.getenv("OPENAI_EMBEDDING_MODEL", OPENAI_EMBEDDING_MODEL))
    endpoint, api_key = get_credentials()
    return AzureOpenAIEmbeddings(
        azure_endpoint=endpoint,
        api_key=api_key,
        azure_deployment=EMBEDDING_DEPLOYMENT,
        openai_api_version=API_VERSION,
    )


def create_vectorstore(texts, metadatas):
    """Embed `texts` and persist the index under EMBEDDINGS_DIRECTORY."""
    vectorstore = FAISS.from_texts(texts=texts, embedding=_embeddings(), metadatas=metadatas)
    os.makedirs(EMBEDDINGS_DIRECTORY, exist_ok=True)
    vectorstore.save_local(os.path.join(EMBEDDINGS_DIRECTORY, VECTORSTORE_NAME), index_name="index")
    return vectorstore


def load_vectorstore():
    """Load the persisted index.

    `allow_dangerous_deserialization` is required because FAISS stores its
    docstore as a pickle. It is safe here only because the file was written by
    `create_vectorstore` on this machine; never point this at a downloaded index.
    """
    return FAISS.load_local(
        folder_path=os.path.join(EMBEDDINGS_DIRECTORY, VECTORSTORE_NAME),
        index_name="index",
        embeddings=_embeddings(),
        allow_dangerous_deserialization=True,
    )


def get_excel_hash(filename: str) -> str:
    """MD5 of the source spreadsheet, used only to detect that it changed."""
    with open(filename, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def load_or_create_vectorstore(excel_path: str):
    """Return an index that matches `excel_path`, rebuilding it if it does not.

    Embedding every row costs an API call per chunk, so the index is cached on
    disk next to a hash of the spreadsheet. A stale hash is the signal to
    rebuild; without it, edits to the spreadsheet would silently never reach the
    generated emails.
    """
    store_dir = os.path.join(EMBEDDINGS_DIRECTORY, VECTORSTORE_NAME)
    hash_path = os.path.join(store_dir, "hash.txt")
    index_path = os.path.join(store_dir, "index.faiss")

    current_hash = get_excel_hash(excel_path)
    stored_hash = None
    if os.path.exists(hash_path):
        with open(hash_path) as handle:
            stored_hash = handle.read().strip()

    if os.path.exists(index_path) and stored_hash == current_hash:
        logger.info("Vector store is up to date; loading from disk.")
        return load_vectorstore()

    logger.info("Vector store missing or spreadsheet changed; rebuilding.")
    df = pd.read_excel(excel_path).fillna("")
    chunks, metadatas = get_text_chunks(rows_to_documents(df))
    vectorstore = create_vectorstore(chunks, metadatas)

    os.makedirs(store_dir, exist_ok=True)
    with open(hash_path, "w") as handle:
        handle.write(current_hash)
    return vectorstore


# --- Generation --------------------------------------------------------------
def make_chat_model():
    """The chat model for both prompt versions: OpenAI if a key is set, else Azure."""
    if use_openai():
        return ChatOpenAI(model=os.getenv("OPENAI_CHAT_MODEL", OPENAI_CHAT_MODEL))
    endpoint, api_key = get_credentials()
    return AzureChatOpenAI(
        azure_endpoint=endpoint,
        api_key=api_key,
        azure_deployment=CHAT_DEPLOYMENT,
        openai_api_version=API_VERSION,
    )


def initialize_chat_models():
    return {"chat": make_chat_model()}


def generate_cold_email(challenge_name: str, company_name: str, vectorstore, chat_model) -> str:
    """Draft one Dutch cold email for `company_name` about `challenge_name`.

    Returns a Dutch message rather than raising when there is nothing to write
    about, because both outcomes are shown to the user in the same place.
    """
    docs = vectorstore.similarity_search(challenge_name, k=RETRIEVAL_K)

    # Semantic search alone is too loose here: challenge titles are short and
    # similar to each other, so an unfiltered match would produce an email about
    # the wrong challenge. Requiring an exact title match trades recall for the
    # guarantee that the facts belong to the challenge that was asked for.
    wanted = challenge_name.strip().lower()
    filtered_docs = [doc for doc in docs if doc.metadata.get("title", "").strip().lower() == wanted]
    if not filtered_docs:
        return f"Geen exacte match gevonden voor '{challenge_name}'."

    _used_sources, combined_text = extract_relevant_info(filtered_docs, challenge_name, chat_model)
    if not combined_text.strip():
        return "Geen relevante informatie gevonden voor deze uitdaging."

    email_prompt = [
        SystemMessage(content=EMAIL_SYSTEM_PROMPT),
        HumanMessage(content=f"Challenge info:\n{combined_text}\n\nCompany name: {company_name}"),
    ]
    return chat_model.invoke(email_prompt).content.strip()


def list_challenges(excel_path: str) -> list[str]:
    """Challenge names in the spreadsheet, in file order.

    Used by the UI to offer a dropdown: the exact-title filter above means a
    typo in a hand-typed name yields no email at all.
    """
    df = pd.read_excel(excel_path).fillna("")
    return [str(name).strip() for name in df[TITLE_COLUMN] if str(name).strip()]
