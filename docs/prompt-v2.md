# Prompt v2: what changed and why

The thesis prompt (v1, in [`prompts.py`](../prompts.py)) produced usable drafts:
the account manager rated five emails mostly 4/5 for content, Dutch and
personalisation. Engagement potential scored 3/5, though, and her comments
listed the same faults again and again:

- placeholders left in the text ("[Naam ondernemer]")
- invented claims ("eerdere deelnemers rapporteerden…")
- a wrong year
- emails of 250–350 words
- hype subjects ("Boost Uw…")
- u and je mixed in one email
- personalisation that stopped at the company name and industry

v2 ([`prompt_v2.py`](../prompt_v2.py)) is a rewrite aimed at those faults. This
page lists each change, the evidence for it, and the code check that enforces
it ([`checks.py`](../checks.py)).

## Changes

| v1 | v2 | Checked in code by |
|---|---|---|
| No grounding rules; "include 3 or more examples" | Facts only from tagged inputs, each logged with a source id; at most one example; gaps go to `missing_info` instead of placeholders | `placeholders`, `unsourced_numbers`, `source_ids` |
| Visible AIDA in four paragraphs plus a 60-word organisation intro | 50–110-word body; AIDA kept as hidden logic; the intro shrinks to one clause | `length` |
| "Enthusiastic, excited" tone; Title Case subjects | Calm, peer-to-peer tone; a 2–5-word sentence-case subject; a banned list of hype and AI-tell phrases | `banned_phrases`, `subject`, `exclamation_marks` |
| Three call-to-action options plus a link | Exactly one question that can be answered in one line; no link in the first email | `single_cta`, `links` |
| No formality setting | `formality` = u or je, never mixed, u/uw in lower case | `formality` |
| Name + industry personalisation | Signals first (the prospect's own activity), then a company fact, then an industry problem | not checkable in code; logged in `personalization_used` |
| Markdown bold and ALL-CAPS "IMPORTANT" | XML-tagged sections, reasons instead of shouting, plain-text output | `markdown`, `dashes` |
| Free text, one email | JSON with `facts_used`, `missing_info` and `self_check`; follow-up steps 2–4 | `schema` |
| No sender identity or opt-out | Signature and opt-out line appended verbatim | `signature_and_opt_out` |

Two checks have no line in the table: `opening` (no "Ik …" opener, no question
as the first sentence) and `company_name` (the exact spelling appears in the
first email). The `self_check` the model fills in is recorded but not trusted;
the code checks above are what decide.

## Evidence, checked against the sources

I re-read each source in December 2026. Where my first draft of the prompt
quoted a number I could not trace to the original, the table says so and gives
the figure the source does support.

| Claim | Status | Source |
|---|---|---|
| Newer models follow instructions literally, so "include 3+ examples" with none retrieved invites invented ones | Confirmed: "GPT-4.1 is trained to follow instructions more closely and more literally than its predecessors" | [OpenAI, GPT-4.1 prompting guide](https://developers.openai.com/cookbook/examples/gpt4-1_prompting_guide) |
| Pitching cuts replies by up to 57% | Confirmed: "Pitching reduces reply rates by as much as 57%" | [Gong Labs](https://www.gong.io/blog/does-cold-email-even-work-any-more-heres-what-the-data-says) |
| Interest CTA: 12% vs 7% replies, 68% vs 41% positive (304k emails) | Partly confirmed. Gong's own page confirms the 304,174-email sample and that the interest CTA performs best on cold email. Its measure is meetings booked, and the figures are only in a chart. The 12/7 and 68/41 numbers come from a secondary summary | [Gong Labs](https://www.gong.io/blog/this-surprising-cold-email-cta-will-help-you-book-a-lot-more-meetings), [secondary](https://growleads.io/blog/interest-based-ctas-vs-meeting-requests-study/) |
| Shorter emails do better (~120 words: 52% vs 19% at 300+) | The 52/19 figure is a booking rate quoted second-hand from lemlist. lemlist's own current data: in Europe, emails under 50 words get 5.07% replies, against 2.49% at 151–200 words. Gong recommends under 100 words | [Mailmeteor citing lemlist](https://mailmeteor.com/learning/newsletter/are-your-cold-emails-too-long), [lemlist](https://www.lemlist.com/blog/cold-email-length), [30MPC with Gong](https://www.30mpc.com/newsletter/the-data-backed-cold-email-formula-the-exact-words-length) |
| Personalisation index: activity 24, industry 6, none 2 | Not traceable; the original is a chart. What Gong states in text: activity-based personalisation "3X your replies", industry-based "88% increase" | [Gong Labs](https://www.gong.io/blog/4-data-backed-ways-to-increase-your-email-reply-rate-and-book-that-meeting) |
| Use XML tags; newer models over-trigger on "CRITICAL / MUST" | Confirmed. Anthropic recommends XML tags, and advises softening "CRITICAL: You MUST…" because recent models "might now overtrigger" | [Anthropic prompting best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) |
| First follow-up +49%; 4+ follow-ups triple spam complaints | +49% is "up to 49% in high-performing campaigns", quoted second-hand from Belkins. I found no source for the tripling. Belkins' own 2026 study: steps 2–6 together bring 58.6% of all replies | [Instantly citing Belkins](https://instantly.ai/blog/follow-up-emails-vs-no-followup/), [Belkins](https://belkins.io/blog/sales-follow-up-statistics) |
| BM25 + reranking: 67% fewer retrieval failures | Confirmed, with a qualifier: it is contextual embeddings + contextual BM25 + reranking, top-20 failure rate 5.7% → 1.9% | [Anthropic, contextual retrieval](https://www.anthropic.com/engineering/contextual-retrieval) |
| Every message needs an opt-out | Confirmed: "Via ieder bericht moet u zich weer eenvoudig kunnen afmelden" (art. 11.7 Telecommunicatiewet); covers ads for a good cause too | [ACM](https://www.acm.nl/nl/spam) |

The prompt text itself is unchanged by these corrections: none of its rules
depended on the exact figures.

## A compliance point the opt-out does not solve

Since 1 October 2009 the Dutch ban on unsolicited commercial email also applies
to messages sent to businesses, and it requires prior consent
([CMS](https://cms.law/en/nld/publication/dutch-new-law-prohibits-b2b-spam);
[ACM](https://www.acm.nl/nl/spam)). A verbatim opt-out line is required in every
message, but it does not make a first email to a prospect who never opted in
lawful. Before this is used for real outreach, the sending organisation needs
its own legal check of who may be emailed. This is not legal advice.
