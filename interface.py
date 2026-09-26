"""Streamlit front end for the cold-email generator.

Run with:  streamlit run interface.py

The app holds no logic of its own; it collects two inputs, calls
`core.generate_cold_email`, and shows the draft for review. Emails are never
sent from here - an account manager always reads the draft first.
"""

import logging
import tempfile

import streamlit as st

from core import (
    EXCEL_FILENAME,
    generate_cold_email,
    initialize_chat_models,
    list_challenges,
    load_or_create_vectorstore,
)

logging.basicConfig(level=logging.INFO)

st.set_page_config(page_title="MKB Werkplaats - email generator", layout="wide")


@st.cache_resource(show_spinner=False)
def _load_resources(excel_path: str):
    """Build/load the index and the chat client once per spreadsheet.

    Without the cache, Streamlit reruns the whole script on every widget change
    and would re-open the index (and re-embed on a cache miss) each time.
    """
    return load_or_create_vectorstore(excel_path), initialize_chat_models()["chat"]


def main() -> None:
    st.title("Marketing email generator")
    st.caption(
        "Drafts a Dutch cold-email invitation for one SME and one innovation "
        "challenge, using the challenge details from the spreadsheet."
    )

    uploaded = st.file_uploader("Challenge spreadsheet (.xlsx)", type=["xlsx"])
    if uploaded:
        # Streamlit hands over bytes, and pandas/FAISS both want a path.
        temp_excel = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
        temp_excel.write(uploaded.read())
        temp_excel.flush()
        excel_path = temp_excel.name
    else:
        excel_path = EXCEL_FILENAME
        st.info(f"No file uploaded - using the bundled sample: {EXCEL_FILENAME}")

    try:
        challenges = list_challenges(excel_path)
    except Exception as exc:
        st.error(f"Could not read the spreadsheet: {exc}")
        return
    if not challenges:
        st.error("The spreadsheet has no rows with a 'Challenge Name'.")
        return

    # A dropdown rather than a free-text field: retrieval requires an exact
    # title match, so a typed name that is one character off returns nothing.
    challenge_name = st.selectbox("Challenge", challenges)
    company_name = st.text_input("Company name", placeholder="e.g. Bakkerij De Vries")

    if not st.button("Generate email"):
        return
    if not company_name.strip():
        st.error("Enter a company name.")
        return

    with st.spinner("Loading challenge data and model..."):
        try:
            vectorstore, chat_model = _load_resources(excel_path)
        except Exception as exc:
            st.error(f"Could not load resources: {exc}")
            return

    with st.spinner("Writing the draft..."):
        try:
            email = generate_cold_email(challenge_name, company_name.strip(), vectorstore, chat_model)
        except Exception as exc:
            st.error(f"Generation failed: {exc}")
            return

    st.markdown("### Draft")
    st.markdown(email)
    st.download_button("Download as .txt", email, file_name="draft.txt")
    st.caption("Review the draft before sending: check the company name, the challenge details and the tone.")


if __name__ == "__main__":
    main()
