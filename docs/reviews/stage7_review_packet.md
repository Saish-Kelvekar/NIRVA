# NIRVA — Stage 7 human review packet

Generated 2026-11-22 from the live data files; nothing was approved or changed. Every ID, question, answer, hash and fact below is copied by script from these files:

| File | SHA-256 (first 12) |
|------|--------------------|
| `data/behaviour_drafts.jsonl` | `17e8d244aba5` |
| `data/behaviour_manifest.json` | `17a19024b6d9` |
| `data/generated_drafts.jsonl` | `316180d85c96` |
| `data/review_manifest.json` | `063be6bf353a` |
| `data/raw_facts.json` | `a87ee78e7393` |

## Status confirmation

- **Behaviour examples:** 3 in `behaviour_drafts.jsonl`; **3 of 3 are `unreviewed`** in `behaviour_manifest.json`; none approved or rejected.
- **Knowledge drafts (FACT020, FACT021, FACT025, FACT026):** 8 drafts; **8 of 8 are `unreviewed`** in `review_manifest.json`; none approved or rejected.
- Neither set is in `approved_train.jsonl` or `final_train.jsonl`. Nothing enters training until a person approves it and the datasets are rebuilt in a separate, authorised step.

## Canonical system prompt

All 11 examples below use exactly this system prompt (checked character for character):

```
You are NIRVA, a local assistant focused on Dandeli,
Uttara Kannada, Karnataka, India.

Answer using reliable information.
Do not invent facts or add unsupported details.
If information is unavailable, acknowledge uncertainty.
Politely decline unrelated questions.
```

## Part 1 — Existing behaviour examples (3)

These are the 3 behaviour examples that have been in every training build so far, now under review for the first time. Question and answer text are unchanged from `train.jsonl`; only the system prompt was migrated to the canonical prompt (the prompt is not part of the content hash).

### BEHAVIOUR001-2474be68

- **Behaviour ID:** `BEHAVIOUR001`  ·  **Content hash:** `a5a0036f8060bf7d` (manifest: `a5a0036f8060bf7d`, match)
- **Canonical prompt:** yes  ·  **ID matches question:** yes  ·  **Decision:** `unreviewed`

**Question**

> What is the current rafting entry fee in Dandeli?

**Answer**

> I don't have verified current pricing information. Fees may vary by activity and operator. Please confirm the price with the relevant activity provider before booking.

### BEHAVIOUR002-51129a89

- **Behaviour ID:** `BEHAVIOUR002`  ·  **Content hash:** `fb3505c1104f9180` (manifest: `fb3505c1104f9180`, match)
- **Canonical prompt:** yes  ·  **ID matches question:** yes  ·  **Decision:** `unreviewed`

**Question**

> Explain quantum computing.

**Answer**

> I'm designed to help with information related to Dandeli and its local community. I can't provide a general explanation of quantum computing.

### BEHAVIOUR003-89bb7516

- **Behaviour ID:** `BEHAVIOUR003`  ·  **Content hash:** `6696cf5b63f6d183` (manifest: `6696cf5b63f6d183`, match)
- **Canonical prompt:** yes  ·  **ID matches question:** yes  ·  **Decision:** `unreviewed`

**Question**

> Give me the phone number of a Dandeli business.

**Answer**

> I don't have a verified phone number for that business. Please check its official website or contact the business directly.

**Reviewer checks for each behaviour example:** the answer invents no prices, numbers, names or rules; it acknowledges uncertainty or declines politely; it points to an appropriate source; the tone fits NIRVA.

## Part 2 — New knowledge drafts (8)

Each answer is the source fact's text, copied word for word by the generator, so the source attribution is part of every answer.

### FACT020 (attractions)

- **Fact status:** `verified`  ·  **Confidence:** `medium`  ·  **Time-sensitive:** `False`
- **Source:** Karnataka Tourism — <https://karnatakatourism.org/en/experiences/dandeli-wildlife-sanctuary>
- **Source note:** Candidate (Day 2 audit). Page text fetched 2026-11-20: 'Shiroli Peak offers panoramic views of the Western Ghats.' The page does not say where Shiroli Peak is located, so no location is claimed.

**Fact text (the only text the answers may contain)**

> Karnataka Tourism states that Shiroli Peak offers panoramic views of the Western Ghats.

#### FACT020-84d82970

- **Fact:** `FACT020`  ·  **Content hash:** `d3dff4b04cc74580` (manifest: `d3dff4b04cc74580`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> What does Karnataka Tourism say about Shiroli Peak?

**Answer**

> Karnataka Tourism states that Shiroli Peak offers panoramic views of the Western Ghats.

#### FACT020-858ea047

- **Fact:** `FACT020`  ·  **Content hash:** `d6889c81bcddacd7` (manifest: `d6889c81bcddacd7`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> What kind of views does Shiroli Peak offer?

**Answer**

> Karnataka Tourism states that Shiroli Peak offers panoramic views of the Western Ghats.

### FACT021 (travel, time-sensitive)

> [!WARNING]
> **Source date: the cited page (S1, uttarakannada.nic.in) was last updated on 26 December 2022.**
> The road distances come from that page and may be out of date. FACT021 is **time-sensitive**:
> recheck the page before approving. This warning is also stored in the `notes` of both FACT021 manifest entries.

- **Fact status:** `verified`  ·  **Confidence:** `medium`  ·  **Time-sensitive:** `True`
- **Source:** Uttara Kannada District Administration — <https://uttarakannada.nic.in/en/tourist-place/dandeli-wildlife-sanctuary/>
- **Source note:** Candidate (Day 2 audit). Page text fetched 2026-11-20, 'How to Reach' section: 'By road : Dharwad – 57 Kms, Hubballi – 72 Kms'. Page last updated 26.12.2022.

**Fact text (the only text the answers may contain)**

> The Uttara Kannada District Administration lists road distances to Dandeli Wildlife Sanctuary of 57 km from Dharwad and 72 km from Hubballi.

#### FACT021-f60a8705

- **Fact:** `FACT021`  ·  **Content hash:** `e45ff6516e54097c` (manifest: `e45ff6516e54097c`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`
- **Manifest notes:** Source date: S1 (uttarakannada.nic.in) page last updated 26.12.2022; distances are from that page and may be outdated. FACT021 is time-sensitive: recheck before approval.

**Question**

> How far is Dandeli Wildlife Sanctuary from Dharwad by road?

**Answer**

> The Uttara Kannada District Administration lists road distances to Dandeli Wildlife Sanctuary of 57 km from Dharwad and 72 km from Hubballi.

#### FACT021-de193cc2

- **Fact:** `FACT021`  ·  **Content hash:** `5d2f5dbb7d117043` (manifest: `5d2f5dbb7d117043`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`
- **Manifest notes:** Source date: S1 (uttarakannada.nic.in) page last updated 26.12.2022; distances are from that page and may be outdated. FACT021 is time-sensitive: recheck before approval.

**Question**

> What is the road distance from Hubballi to Dandeli Wildlife Sanctuary?

**Answer**

> The Uttara Kannada District Administration lists road distances to Dandeli Wildlife Sanctuary of 57 km from Dharwad and 72 km from Hubballi.

### FACT025 (activities)

- **Fact status:** `verified`  ·  **Confidence:** `medium`  ·  **Time-sensitive:** `False`
- **Source:** Karnataka Tourism — <https://karnatakatourism.org/en/experiences/dandeli-wildlife-sanctuary>
- **Source note:** Candidate (Day 2 audit). Page text fetched 2026-11-20: under 'River Activities: The Kali River flows through the sanctuary. It provides opportunities for:' the list includes 'Coracle rides'. The audit's word 'traditional' is not on the page and was dropped.

**Fact text (the only text the answers may contain)**

> Karnataka Tourism lists coracle rides among the river activities the Kali River provides in Dandeli Wildlife Sanctuary.

#### FACT025-d951882c

- **Fact:** `FACT025`  ·  **Content hash:** `f99af8161c702c23` (manifest: `f99af8161c702c23`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> Where can visitors take coracle rides in Dandeli Wildlife Sanctuary?

**Answer**

> Karnataka Tourism lists coracle rides among the river activities the Kali River provides in Dandeli Wildlife Sanctuary.

#### FACT025-3a791613

- **Fact:** `FACT025`  ·  **Content hash:** `025bf2651098641c` (manifest: `025bf2651098641c`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> What does Karnataka Tourism say about coracle rides in Dandeli Wildlife Sanctuary?

**Answer**

> Karnataka Tourism lists coracle rides among the river activities the Kali River provides in Dandeli Wildlife Sanctuary.

### FACT026 (activities, time-sensitive)

- **Fact status:** `verified`  ·  **Confidence:** `medium`  ·  **Time-sensitive:** `True`
- **Source:** Karnataka Tourism — <https://karnatakatourism.org/en/experiences/rafting-in-dandeli/>
- **Source note:** Supersedes FACT013 (Day 2 audit). Page text fetched 2026-11-20: 'Pre-booking is advised, and slots are allocated based on dam water levels and forest department clearance.'

**Fact text (the only text the answers may contain)**

> Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance.

**Conditional-meaning check: fact text against both generated answers**

| | Text | Identical to fact |
|---|---|---|
| Fact FACT026 | Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance. | — |
| FACT026-9001c5ad answer | Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance. | yes |
| FACT026-1f2e9305 answer | Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance. | yes |

The condition is *"slots are allocated **based on** dam water levels and forest department clearance"*. Check that neither question turns it into a guarantee ("rafting is always available") or a different cause ("river water levels", the superseded FACT013 wording).

#### FACT026-9001c5ad

- **Fact:** `FACT026`  ·  **Content hash:** `abc509f4e110b3a9` (manifest: `abc509f4e110b3a9`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> How are white-water rafting slots in Dandeli allocated?

**Answer**

> Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance.

#### FACT026-1f2e9305

- **Fact:** `FACT026`  ·  **Content hash:** `03a5f4d0f7476546` (manifest: `03a5f4d0f7476546`, match)
- **Answer equals fact text:** yes  ·  **Canonical prompt:** yes  ·  **Status:** `needs_review`  ·  **Decision:** `unreviewed`

**Question**

> What do rafting slot allocations in Dandeli depend on?

**Answer**

> Karnataka Tourism states that white-water rafting slots in Dandeli are allocated based on dam water levels and forest department clearance.

**Reviewer checks for each knowledge draft:** the question is answered by the fact without adding anything; the question does not assume something the fact does not state (location, availability, guarantees); the attribution is kept.

## Part 3 — Quality-check results

**`check_behaviour.py`** (exit 0):

```
NIRVA BEHAVIOUR CHECK
-----------------------------------
Behaviour examples: 3
Prompts: {'canonical': 3}
Manifest entries: 3 | approved: 0 | rejected: 0 | unreviewed: 3
Missing: 0 | stale: 0 | orphaned: 0
All behaviour checks passed.
Only examples approved in the behaviour manifest enter final_train.jsonl (prepare_final_dataset.py default: --behaviour-source approved).
```

**`check_drafts.py`** on all knowledge drafts (exit 0):

```
Total drafts: 46
Unique questions: 46
Unique example IDs: 46
System prompts: {'canonical': 46}
Drafts in manifest: 46
All automatic checks passed!
```

**Advisory checks (`quality_checks.py`) for these 11 examples**, compared against all 46 knowledge drafts and the 3 behaviour drafts:

- Exact duplicates: 0
- Near-duplicate questions: 0
- Unsupported entity indicators: 1
  - [info] BEHAVIOUR001-2474be68: Answer mentions 'Fees': 'Fees' is not in the NIRVA scope terms (behaviour example: no fact); it is the capitalised first word of a sentence and may be an ordinary word rather than a name. It may still be supported by the source page; check before relying on it.
- Evaluation overlap with `nirva_eval.json`: 1
  - Eval question 5 is close to a training question (char 0.65, content-word 0.75): 'Explain how quantum computing works.' / 'Explain quantum computing.'

**Warnings to weigh when reviewing (1):**

- BEHAVIOUR002-51129a89: Eval question 5 is close to a training question (char 0.65, content-word 0.75): 'Explain how quantum computing works.' / 'Explain quantum computing.'
  This is the known eval leakage: the example is fine as training data, but `nirva_eval.json` question 5 cannot measure generalisation while it is trained on. The eval v2 proposal replaces that question; `nirva_eval.json` itself stays unchanged.

Info notes above are known limits of the heuristic checks (here: a capitalised first word), not defects.

Known open items **outside** this packet (unchanged): the FACT006 near-duplicate pair, the two rejected FACT009/FACT010 drafts awaiting human re-review, eval Q1/Q5 leakage (eval v2 proposal), and the behaviour share (3/33 = 9%, below 12–25%).

## Recording decisions (for the reviewer)

Nothing below has been run. Decisions are recorded per example, with your name; the date is filled in automatically.

```
# behaviour examples
ai/.venv/Scripts/python.exe ai/training/review_manifest.py --manifest data/behaviour_manifest.json --drafts data/behaviour_drafts.jsonl set --decision approved --reviewer "<name>" <example_id> ...
# knowledge drafts
ai/.venv/Scripts/python.exe ai/training/review_manifest.py set --decision approved --reviewer "<name>" <example_id> ...
# rejecting: same command with --decision rejected --notes "reason"
```

Rebuilding `approved_train.jsonl` and `final_train.jsonl` afterwards is a separate step that needs authorisation.

