"""Streamlit front end for the cold-email generator.

Run with:  streamlit run interface.py

The app holds no logic of its own. It offers both prompt versions:

- v1 (thesis): challenge + company name in, free-text email out.
- v2: a sample prospect (contact, signals, formality) in, a JSON draft out,
  shown next to the list of checks it fails.

Emails are never sent from here; an account manager always reads the draft.
"""

import logging
import tempfile

import streamlit as st

import outreach
from core import (
    EXCEL_FILENAME,
    generate_cold_email,
    initialize_chat_models,
    list_challenges,
    load_or_create_vectorstore,
    make_chat_model,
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


@st.cache_resource(show_spinner=False)
def _chat_model():
    return make_chat_model()


def main() -> None:
    st.title("Marketing email generator")
    version = st.radio("Prompt version", ["v2", "v1 (thesis)"], horizontal=True)
    if version == "v2":
        main_v2()
    else:
        main_v1()


def main_v1() -> None:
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


def show_problems(problems) -> None:
    if not problems:
        st.success("Passes every check.")
        return
    st.error(f"{len(problems)} check(s) failed. Fix these before sending:")
    for problem in problems:
        st.markdown(f"- `{problem.check}`: {problem.detail}")


def main_v2() -> None:
    st.caption(
        "Pick a sample prospect. The draft is written from the challenge row, the prospect's "
        "details and its signals only, then checked in code against every rule in prompt v2."
    )
    sender = outreach.load_json(outreach.SENDER_PATH)
    prospects = outreach.load_json(outreach.PROSPECTS_PATH)["prospects"]
    labels = {f"{p['id']}: {p['prospect']['company_name'] or '(no name)'}": p for p in prospects}
    prospect = labels[st.selectbox("Sample prospect", list(labels))]

    with st.expander("What the model gets about this prospect"):
        st.write(f"Challenge: **{prospect['challenge']}**  \n_{prospect['note']}_")
        st.json({k: prospect[k] for k in ("prospect", "contact", "signals")})

    left, right = st.columns(2)
    formality = left.selectbox(
        "Formality", ["u", "je"], index=["u", "je"].index(prospect["settings"]["formality"])
    )
    ctas = ["interest", "send_info", "short_call"]
    cta = right.selectbox("Call to action", ctas, index=ctas.index(prospect["settings"]["cta_type"]))

    # The thread so far, per prospect, so follow-ups can be drafted in order.
    thread = st.session_state.setdefault(f"thread_{prospect['id']}", [])
    step = len(thread) + 1
    label = "Draft first email" if step == 1 else f"Draft follow-up (step {step})"
    if step <= 4 and st.button(label, key="draft"):
        row = outreach.read_challenge(EXCEL_FILENAME, prospect["challenge"])
        with st.spinner("Writing the draft..."):
            try:
                draft = outreach.draft_email(
                    _chat_model(),
                    sender,
                    row,
                    prospect["prospect"],
                    prospect["contact"],
                    prospect["signals"],
                    {"formality": formality, "cta_type": cta, "sequence_step": step},
                    previous_emails=[d.emails[0] for d in thread if d.emails],
                )
            except Exception as exc:
                st.error(f"Generation failed: {exc}")
                return
        thread.append(draft)
        st.rerun()  # redraw so the button offers the next step

    for number, draft in enumerate(thread, start=1):
        result = draft.result or {}
        st.markdown(f"### Step {number}")
        if result.get("status") == "needs_input":
            st.warning("The model asked for more input instead of writing an email:")
            st.write(result.get("missing_info"))
        for email in draft.emails:
            if email.get("subject"):
                st.text_input("Subject", email["subject"], key=f"s{id(draft)}")
            st.text_area("Body", email.get("body", ""), height=320, key=f"b{id(draft)}")
        show_problems(draft.problems)
        if result.get("facts_used"):
            with st.expander("Facts used, with their sources"):
                st.table(result["facts_used"])
        for key in ("missing_info", "warnings"):
            if result.get(key) and result.get("status") != "needs_input":
                st.info(f"{key}: " + "; ".join(map(str, result[key])))

    if thread and st.button("Start over"):
        thread.clear()
        st.rerun()


if __name__ == "__main__":
    main()
