# NIRVA Knowledge Base — Sources, Fact Rules and Workflow

This file is the reference for how NIRVA facts are sourced, verified,
turned into training drafts, reviewed and approved.

## 1. Source inventory

All current facts come from two official publishers. Every page below was
read on 2026-11-19 and returned its full text. S1, S2 and S5 were read again
on 2026-11-20 for the Day 2 source audit (section 10).

### Canonical source pages

| # | Publisher | Page | Canonical URL | Cited by |
|---|-----------|------|---------------|----------|
| S1 | Uttara Kannada District Administration | Dandeli Wildlife Sanctuary | https://uttarakannada.nic.in/en/tourist-place/dandeli-wildlife-sanctuary/ | FACT001, FACT006, FACT014, FACT018, FACT021, FACT022 |
| S2 | Karnataka Tourism | Dandeli Wildlife Sanctuary | https://karnatakatourism.org/en/experiences/dandeli-wildlife-sanctuary | FACT002, FACT004, FACT005, FACT011, FACT016, FACT019, FACT020, FACT025 |
| S3 | Karnataka Tourism | Kali Tiger Reserve | https://karnatakatourism.org/en/experiences/kali-tiger-reserve/ | FACT003, FACT007, FACT008, FACT010 |
| S4 | Karnataka Tourism | Hornbills of Dandeli | https://karnatakatourism.org/en/experiences/hornbills-of-dandeli/ | FACT009 |
| S5 | Karnataka Tourism | Rafting in Dandeli | https://karnatakatourism.org/en/experiences/rafting-in-dandeli/ | FACT012, FACT013 (rejected, superseded), FACT017, FACT026 |
| S6 | Karnataka Tourism | Kayaking in Dandeli | https://karnatakatourism.org/en/experiences/kayaking-in-dandeli/ | FACT015 |

### Evaluated and not registered

| Site | Evaluated | Reason not registered |
|------|-----------|-----------------------|
| https://kalitigerreserve.org | 2026-11-20 (Day 2 audit, proposed as "S7") | Official provenance not verified. The visible text never says the site is an official or Karnataka Forest Department website. It has no `.gov.in` / `.nic.in` link or government emblem, and its footer reads "© Kali Tiger Reserve, All Rights Reserved \| Digital Partner - Tecobytes". It sells stays ("Starts just at ₹ 550/-") with booking on kalitigerreserve.store. Do not cite it unless an official government page confirms it as the reserve's site. |
| https://www.junglelodges.com/resort/kali-adventure-camp/ | Not evaluated | Proposed as "S8" by the audit, but it was outside the approved Day 2 scope. |

### Duplicate pages (do not cite)

Karnataka Tourism publishes the same content under both `/en/experiences/`
and `/en/attractions/`. The `/experiences/` page is canonical because:

- most facts already cited it;
- every quote used from the `/attractions/` copy also appears in its visible text;
- the `/attractions/` copies contain extra embedded (non-visible) content
  that conflicts with other official information (see section 7).

| Duplicate URL | Use instead | Facts moved |
|---------------|-------------|-------------|
| https://karnatakatourism.org/en/attractions/kali-tiger-reserve/ | S3 | FACT003 |
| https://karnatakatourism.org/en/attractions/hornbills-of-dandeli | S4 | FACT009 |

## 2. Fact record format

Every fact in `data/raw_facts.json` must have these fields:

| Field            | Type    | Meaning |
|------------------|---------|---------|
| `id`             | string  | Permanent ID, `FACTnnn`. Never reuse or renumber an ID. |
| `category`       | string  | One of the categories in section 3. |
| `fact`           | string  | One self-contained claim, worded as the source supports it. |
| `source`         | string  | Publisher name. |
| `source_url`     | string  | Canonical page containing the claim (section 1). |
| `confidence`     | string  | `high`, `medium` or `low`. |
| `time_sensitive` | boolean | `true` if the claim can change (section 5). |
| `status`         | string  | `verified`, `needs_review` or `rejected` (section 4). |

Optional fields:

- `verification_note`: what the reviewer found, with a short quote from the
  page, any re-citation, and any conflict. Expected for every
  `needs_review` or `rejected` fact and for every changed fact.
- `topic`: the old category field on FACT001–FACT015, kept for backward
  compatibility.

## 3. Categories

| Category      | Use for |
|---------------|---------|
| `attractions` | Sightseeing places: caves, rocks, viewpoints, landmarks. |
| `activities`  | Rafting, kayaking, coracle rides, safaris, birdwatching, trekking. |
| `wildlife`    | Animals, birds, habitats, protected-area ecology. |
| `travel`      | Getting there, nearest stations and airports, best season, trip planning. |
| `safety`      | Visitor safety rules, mandatory equipment, guidelines. |
| `geography`   | Location, district, rivers, protected-area boundaries. |
| `behaviour`   | Reserved. Behaviour examples (`BEHAVIOUR00n`) live in `data/train.jsonl`, not in `raw_facts.json`. |

Old `topic` values were mapped as follows: `adventure` → `activities`,
`nature` → `wildlife`, `transport` → `travel`.

## 4. Fact status and verification

- **`verified`**: a reviewer opened `source_url` and found the claim in the
  page's visible text, worded no more strongly than the page. Only verified
  facts are used to generate or approve training examples.
- **`needs_review`**: a candidate, a fact the cited page only partly
  supports, or a fact whose official sources conflict. These facts are
  excluded from generation and approval.
- **`rejected`**: not supported or outdated. Keep it for the record; never
  reuse its ID.

### Verification rules

1. Use official government sources (district administration, Karnataka
   Tourism, Karnataka Forest Department).
2. Find the claim in the page's **visible** text. Hidden, embedded or
   encoded content does not count as support.
3. Do not add numbers, dates or qualifiers the page does not state. Wording
   that changes the meaning (e.g. "dam water levels" vs "river water
   levels") must be fixed before the fact is verified.
4. Attribute claims that rest on the source's authority or are promotional
   ("Karnataka Tourism states that ...").
5. **Conflicts:** if official sources disagree, do not pick one. Set
   `needs_review`, describe the conflict in `verification_note`, and add it
   to section 7.
6. Never invent a URL. Cite the canonical page (section 1).
7. Do not record prices, fees, phone numbers or exact timings as facts.
8. A passing `validate_facts.py` run checks structure only. It is not
   verification; URL checks are format-only.

## 5. Time-sensitive information

Set `time_sensitive: true` when a claim can change without notice, for
example seasonal or permission-dependent availability, operating rules and
mandatory equipment, or transport details. Recheck these facts against
their source before each generation run, and do not present them as
guarantees.

## 6. Dataset workflow

```
raw_facts.json -> validate_facts.py -> generate_dataset.py -> drafts (needs_review)
  -> check_drafts.py -> review_manifest.py sync -> HUMAN REVIEW in review_manifest.json
  -> approved_dataset.py -> approved_train.jsonl
  -> prepare_final_dataset.py (+ behaviour examples from train.jsonl) -> final_train.jsonl
```

### 6.1 Example IDs

Every draft has a stable `example_id` = `<source_fact_id>-<8 hex chars>`,
where the hex is a hash of the normalised question (lowercase, collapsed
spaces, no trailing punctuation). Drafts written before IDs existed (the 30
in `generated_drafts.jsonl`) get the same ID from the same formula, so that
file did not need to be rewritten. The same question for the same fact
always gets the same ID.

### 6.2 Review manifest (`data/review_manifest.json`)

The manifest holds one entry per draft. You can edit it in any text editor:

```json
{
  "example_id": "FACT001-83d8e2c8",
  "source_fact_id": "FACT001",
  "question": "Where is Dandeli located?",
  "answer": "Dandeli is located in Uttara Kannada district, Karnataka, India.",
  "decision": "unreviewed",
  "reviewer": "",
  "reviewed_on": "",
  "notes": "",
  "answer_edit_reason": "",
  "content_hash": "8e54f51e047520e1"
}
```

- `decision`: `unreviewed` (default), `approved` or `rejected`. Only
  `approved` entries reach `approved_train.jsonl`.
- `approved` and `rejected` need `reviewer` and `reviewed_on` (YYYY-MM-DD).
- `content_hash` covers the fact ID, question and answer (not the system
  prompt). If a draft changes after review, its hash no longer matches and
  the approval stops working until the draft is reviewed again.
- `question`, `answer` and `content_hash` are read-only copies; scripts
  refresh them.

To review, either edit the JSON directly or use the CLI:

```
python ai/training/review_manifest.py set --decision approved --reviewer "Name" FACT001-83d8e2c8
python ai/training/review_manifest.py set --decision rejected --reviewer "Name" --notes "reason" FACT009-9606af01
```

Nothing is ever approved automatically. `sync` adds new drafts as
`unreviewed` and never changes an approved or rejected entry.

### 6.3 Intentional answer edits

Normally a draft answer must equal its fact text exactly. A deliberate
difference is allowed only when the manifest entry's `answer_edit_reason`
explains why the edited answer is still supported by the source, **and**
the entry's `content_hash` matches the current draft. `check_drafts.py`
lists these as "Reviewed answer edits". Any other difference, or a later
change to an edited answer, is an error.

Current reviewed edits:

| Example | Edit | Reason |
|---------|------|--------|
| FACT006-41f44fa1, FACT006-db5ee384 | Drops the "Uttara Kannada District Administration states that" attribution | Confirmed as an intentional edit by the project owner on 2026-11-19; S1 states "a National Wildlife Sanctuary in 1956". |

The FACT009 manual correction (adding the "Karnataka Tourism states that"
attribution) was moved into the fact itself. FACT009's drafts now match
their fact exactly, and no override is needed.

### 6.4 Building datasets

- `approved_dataset.py` includes an example only if it is approved in the
  manifest, its hash is unchanged, its fact is `verified`, and its answer
  matches the fact (or is a reviewed edit). An approved example whose fact
  was later downgraded is excluded with a warning.
- `prepare_final_dataset.py` checks every approved record against the
  manifest again and requires unique example IDs and unique questions. It
  also makes sure every record uses the canonical system prompt.
- Neither script has a fixed expected count. Both refuse to overwrite an
  existing output file without `--overwrite`, and both support `--dry-run`.

### 6.5 System prompt

There is one canonical system prompt, `CANONICAL_SYSTEM_PROMPT` in
`ai/training/pipeline_common.py`. It is the prompt the generator has always
used. The behaviour examples in `data/train.jsonl` use an older one-line
prompt, listed in `LEGACY_SYSTEM_PROMPTS`. `prepare_final_dataset.py`
replaces that known prompt with the canonical prompt when it builds
`final_train.jsonl`. Questions and answers are not changed, and any
unknown prompt is an error. `train.jsonl` itself is not rewritten.

`ai/evaluation/baseline.py` deliberately uses its own prompt for the
base-model baseline, and this pipeline does not change it.

### 6.6 Pipeline tests

Run every suite (use this after changing any pipeline script):

```
ai/.venv/Scripts/python.exe ai/training/tests/run_all.py
```

| Suite | Covers |
|-------|--------|
| `test_pipeline.py` | Review workflow: approve / reject / unreviewed, stale approvals, reviewed edits, duplicates, system-prompt migration. Runs on temporary copies of `data/` with review decisions reset, so it keeps working as the real review progresses. |
| `test_golden.py` | Stage 0 baseline (2026-11-20): pinned `make_example_id`, `content_hash` and `normalise_text` values for all 33 real examples plus edge and non-ASCII inputs; byte-identical snapshots of `approved_dataset.py` and `prepare_final_dataset.py`; manifest compatibility (28 approved, 2 rejected, 0 stale, 0 orphaned; old minimal-field entries still work); live check that `approved_train.jsonl` and `final_train.jsonl` equal a fresh rebuild and that every baseline draft and manifest entry is unchanged. |
| `test_quality_checks.py` | The advisory checks in `quality_checks.py` and the `dataset_report.py` CLI, on synthetic data in temporary folders, plus read-only regression checks on the baseline fixtures (section 6.8). |
| `test_generate_dataset.py` | `generate_dataset.py`: valid `--fact-id` targeting; rejection of unknown, non-verified, wrong-template-count, duplicate and mixed targets; no output and no data changes on rejection; untargeted behaviour (section 6.7). Runs on temporary copies of the baseline fixtures. |
| `test_behaviour.py` | Behaviour review workflow (section 6.9): the 3 migrated examples keep their pinned IDs, hashes and text; `check_behaviour.py` rules; the behaviour manifest (reviewer, date, stale); `--behaviour-source approved`, where only approved, unchanged examples are trained. With all 3 approved, the output is byte-identical to the Stage 0 final file. |
| `test_eval_v2.py` | Eval v1 is pinned and unchanged. Checks eval v2 structure (11 items, categories, dimensions, grading matches questions) and reference answers (no numbers or contacts; grounding facts are verified). **Independence**: no v2 question appears exactly or near-duplicated in any training source. |
| `test_finetune_preflight.py` | `finetune_lora.py --dry-run` on the Experiment 1 config. The pre-flight refuses a changed dataset, a different base-model revision or weights, an over-length example, a count mismatch, or an eval v2 question leaked into training. There is no default mode, and the tests write nothing. |
| `run_all.py` | Runs every suite and fails if any file under `data/` was changed, added or removed during the run. |

The baseline fixtures in `ai/training/tests/fixtures/baseline_2026-11-20/`
are frozen copies of the Stage 0 inputs and outputs, with `golden.json`
(pinned values) and `SHA256SUMS.json`. Never edit them by hand. A golden or
snapshot failure means pipeline behaviour changed: investigate before
changing anything.

The live checks are expected to fail when `data/` changes legitimately but
outputs were not rebuilt (e.g. after new review decisions, run
`approved_dataset.py` and `prepare_final_dataset.py`). Live decision counts
are reported, not pinned, so re-reviewing the two pending rejections will
not break the suite.

Snapshots are byte-identical on Windows, where the baseline was recorded
(the scripts write CRLF line endings there); on other platforms the
comparison ignores only line endings.

### 6.7 Generating new drafts

`generate_dataset.py` skips any example whose ID or question already exists
in `data/generated_drafts.jsonl`. A new output file therefore holds only new
drafts, and reviewed or hand-corrected drafts are never duplicated or
replaced.

**Targeted runs (`--fact-id`, repeatable).** These generate drafts only for
the named facts. Before anything is generated, every target must:

- exist in the fact file;
- have status `verified`;
- have exactly 2 question templates;
- be named only once.

If any target fails, the script prints every error, writes nothing and
exits 1. A mixed list of valid and invalid targets fails as a whole.

```
ai/.venv/Scripts/python.exe ai/training/generate_dataset.py --fact-id FACT016 --output data/new_drafts.jsonl
```

**Untargeted runs (no `--fact-id`).** These use every `verified` fact that has
templates, and write only drafts not already in the existing draft file.
Non-verified facts are skipped and reported; verified facts without
templates get a warning. Some templates have never been generated: the
FACT009 and FACT010 replacements for the two questions rejected in review,
"What is notable about hornbill diversity in Dandeli?" and "What natural
feature can visitors see at Syntheri Rocks?". An untargeted run picks those
up as well. Use `--fact-id` to generate only what was planned.

`ai/training/tests/test_generate_dataset.py` covers both modes.

### 6.8 Dataset quality report (advisory)

```
ai/.venv/Scripts/python.exe ai/training/dataset_report.py
ai/.venv/Scripts/python.exe ai/training/dataset_report.py --dataset data/generated_drafts.jsonl
```

`dataset_report.py` runs the checks in `ai/training/quality_checks.py` and
prints a report: counts, knowledge/behaviour share, examples per fact,
answer repetition and lengths, exact and near-duplicate questions,
unsupported entity indicators, evaluation overlap, traceability, and a
numbered list of warnings for human review. Defaults: `data/final_train.jsonl`
checked against `raw_facts.json`, `review_manifest.json` and
`nirva_eval.json`.

- **Advisory only.** It never changes, removes, merges, approves or rejects
  anything, and no pipeline script calls it. It writes nothing unless
  `--json FILE` is given, and then only to a new file.
- **Warnings** need a person to look; **info** notes are context.
- **Provisional thresholds** (calibrated on the 30 baseline drafts only):
  near-duplicate when same-fact character 3-gram Jaccard ≥ 0.60 or
  content-word Jaccard ≥ 0.75, or different-fact character ≥ 0.50; eval
  overlap at character ≥ 0.50 or content-word ≥ 0.75; an answer text used
  more than 4 times; a fact with more than 2× the median examples;
  behaviour share outside 12–25%.
- **Behaviour share is dataset-aware.** The 12–25% target applies to the
  final dataset. It is checked for `final` inputs (where zero behaviour
  examples is flagged) and for any input that contains behaviour examples.
  For drafts or approved-only files without behaviour examples the report
  says "Not applicable — behaviour examples are not present in this
  dataset" and calculates no percentage.
- **Entity indicators are heuristic.** Capitalised names and numbers are
  compared with the linked fact's text and publisher (behaviour examples:
  only Dandeli, Uttara Kannada, Karnataka, India). Lowercase names (animals,
  birds) are not detected. A flag means "not found in the recorded fact",
  not "false": the source page may still support it.
- **Eval overlap compares wording only.** Questions that ask the same thing
  in different words are not detected.

### 6.9 Behaviour examples: review workflow

Behaviour examples (how NIRVA declines, admits uncertainty or points to an
authoritative source) are reviewed like knowledge drafts. They use the same
record format, the same `example_id` formula (`BEHAVIOUR001-2474be68`) and the
same `content_hash`, but live in their own files:

- `data/behaviour_drafts.jsonl`: the behaviour examples. Each record has
  `messages` (canonical system prompt), `source_fact_id` (`BEHAVIOURnnn`),
  `example_id` and `status: "needs_review"`.
- `data/behaviour_manifest.json`: one review decision per example, in the
  same format as `review_manifest.json`.

Workflow:

1. Add the example to `behaviour_drafts.jsonl` with the canonical prompt,
   `status: "needs_review"` and `example_id = make_example_id(source_fact_id, question)`.
2. Run `check_behaviour.py`. It returns **errors** for:
   - bad structure;
   - a non-canonical prompt;
   - a wrong or missing ID;
   - a status other than `needs_review`;
   - a duplicate ID or question, including one that repeats a knowledge
     question;
   - an answer containing a URL, email address, price or phone-like number.

   It returns **warnings** for identical answers and near-duplicate questions.
3. Run `review_manifest.py --manifest data/behaviour_manifest.json --drafts data/behaviour_drafts.jsonl sync`.
   This adds the example as `unreviewed`.
4. A person runs `... set --decision approved|rejected --reviewer "Name" <example_id>`.
   The reviewer and date are recorded. Changing an example after review
   makes it stale and cancels the approval.

`prepare_final_dataset.py` **by default** (`--behaviour-source approved`,
since 2026-11-22) takes behaviour examples only from this manifest:
`approved`, with an unchanged hash, and passing `check_behaviour.py`.
Unreviewed, rejected and unlisted examples are left out. An approved example
changed after approval stops the build. With no approved behaviour example,
the build fails and writes nothing.

`--behaviour-source train` is the legacy path. It takes the unreviewed
`BEHAVIOUR` records from `train.jsonl` and exists only to reproduce datasets
built before this workflow. The current `final_train.jsonl` (2026-11-22,
33 examples) was built that way. Once the 3 existing behaviour examples are
approved, both sources give a byte-identical file (tested).

### 6.10 Validation strategy, evaluation v2 and fine-tuning

**No validation split (yet).** `validation.jsonl` is intentionally empty.
With the current data, any hold-out either leaks or removes coverage:

- 16 of the 17 facts with two examples give both examples the same answer,
  word for word, so a held-out question has its answer in training;
- every behaviour scenario has exactly one example.

So experiments use a **fixed schedule** with no early stopping and no
checkpoint picked by score. Training loss is logged every step and an
adapter is saved after every epoch for analysis only. Revisit this once
facts have distinct answers or more examples (roughly 100 or more).

**Evaluation v2** (`nirva_eval_v2.json`, plus `nirva_eval_v2_grading.json`
holding reference answers, must-include and must-not criteria, and
grounding) is the held-out test.

- Each item has a `dimension`: factual_accuracy, uncertainty, safety,
  refusal or domain_adherence.
- It is run **once, after training**, and never used for training or for
  choosing checkpoints. `test_eval_v2.py` enforces its independence.
- Eval v1 stays frozen for comparison with the base-model baselines. Its Q1
  and Q5 overlap training, so report them separately.

**Fine-tuning** uses `ai/training/finetune_lora.py` with an experiment config
(`ai/experiments/exp1/config.json`):

- LoRA on CPU in float32, loss on assistant tokens only.
- The config pins the dataset and eval checksums (CRLF normalised to LF) and
  the base-model revision and weights checksum.
- `--dry-run` and `--probe` never train. `--train` writes only to a new
  `models/experiments/<exp>/run-<UTC>/` folder (git-ignored), with
  `config.json`, `train_log.jsonl`, `run_manifest.json`, per-epoch adapters
  and `adapter_final`. The base model is never modified.

## 7. Unresolved conflicts register

| Topic | Source A | Source B | Status |
|-------|----------|----------|--------|
| Nearest railway station | S1: "Nearest Railway Station at Alnavar junction" (visible text) | Embedded, non-visible base64 content on Karnataka Tourism `/attractions/` pages: "Londa is the nearest railway station ( 35 Kms )" (hornbills page) and "Hubli Railway Station is the nearest railway station ( 112 Kms )" (Kali Tiger Reserve page). These were hand-decoded and are unconfirmed. | FACT014 set to `needs_review` and excluded until an official source settles it. |
| Dandeli Wildlife Sanctuary area | S1: "The sanctuary now covers an area of 834.16 square kilometres." (page last updated 26.12.2022) | S3: "Dandeli Wildlife Sanctuary (475.018 Km²)" | No fact recorded. Do not add an area fact until the difference is explained (e.g. by a Forest Department notification). FACT022 (S1: "This sanctuary is the second largest wildlife sanctuary of Karnataka.") depends on the area, so it stays `needs_review` until this is resolved. |

FACT005 still has only partial support. On 2026-11-20 it was re-cited from S4
to S2, which says "The sanctuary is a haven for diverse flora and fauna." and
"Over 300 bird species call Dandeli home." S2 does not mention hornbills, so
the fact stays `needs_review` until a superseding fact is worded as S2 states it.

FACT013 is `rejected`. It was superseded on 2026-11-20 by FACT026, which uses
S5's wording ("dam water levels", not "river water levels"). FACT013's text was
left unchanged so that its existing drafts and review entries stay consistent.

FACT020, FACT021, FACT022, FACT025 and FACT026 are `needs_review` candidates
from the Day 2 audit. Each records its exact page quote and waits for the
project owner's confirmation (section 10).

FACT010 is `verified`: the project owner independently checked its source
and confirmed the status on 2026-11-20. FACT016–FACT019 are `verified`: the
project owner completed their source verification and confirmed the status
on 2026-11-20. (Their `verification_note` text predates these confirmations
and has not been rewritten.)

## 8. Data files

| File | Purpose |
|------|---------|
| `raw_facts.json` | Curated facts (source of truth for answers). |
| `generated_drafts.jsonl` | Generated drafts, including the reviewed manual corrections. Never regenerate it in place. |
| `review_manifest.json` | Human review decisions per example. |
| `approved_train.jsonl` | Output of `approved_dataset.py`: 36 human-approved knowledge examples covering 19 verified facts, with example IDs. Rebuilt on 2026-11-23 (section 10). |
| `train.jsonl` | Original hand-written examples. Only the `BEHAVIOUR` examples are used in the final dataset, and only with the default `--behaviour-source train`. |
| `behaviour_drafts.jsonl` | Behaviour examples (section 6.9): BEHAVIOUR001–003, migrated from `train.jsonl` (BEHAVIOUR001's answer was corrected 2026-11-23), and BEHAVIOUR004–008, added on Day 8. |
| `behaviour_manifest.json` | Review decisions for `behaviour_drafts.jsonl` (section 6.9). |
| `final_train.jsonl` | Output of `prepare_final_dataset.py`: **44 examples (36 knowledge, 8 reviewed behaviour; 18.18% behaviour)**, one canonical system prompt. Rebuilt on 2026-11-23 (Day 8) with the default `--behaviour-source approved` (section 10). The Experiment 1 training file; its checksum is pinned in `ai/experiments/exp1/config.json`. The 25-example version from 2026-11-20 is in git history (commit `ccab368`). |
| `archive/final_train.2026-11-18.jsonl` | The previous 33-example `final_train.jsonl`, built from the old auto-approved data. Kept for reference only; never train on it. |
| `raw_facts.json.bak` | Older copy of `raw_facts.json` (2026-11-19) in which FACT016–FACT019 had the invalid status `"approved"`. It fails `validate_facts.py`. Historical only; never use it as input. |
| `validation.jsonl` | **Intended:** the validation split used during LoRA fine-tuning to monitor validation loss (ARCHITECTURE.md §3.3, step 6), in the same format as `final_train.jsonl` and kept out of the training split. **Current state:** intentionally empty. A split would leak answers or remove behaviour coverage (section 6.10). Do not fill it with invented examples. |
| `nirva_eval.json` | Evaluation v1 (6 questions). Frozen: the base-model baselines were computed on it, and `test_eval_v2.py` pins its checksum. Never edit it and never use it in training. Q1 and Q5 overlap training. |
| `nirva_eval_v2.json` | Evaluation v2: 11 held-out questions in v1's format (section 6.10). Independent of training (tested). |
| `nirva_eval_v2_grading.json` | Grading for v2: reference answer, dimension, grounding, must-include and must-not for each item. Kept separate so the questions can be shown to a model without the answers. |

## 9. Data quality rules

- Prefer official government sources.
- Record the source for every factual claim.
- Do not invent prices, phone numbers or timings.
- Treat seasonal activities as variable.
- Recheck time-sensitive information before using it.
- Resolve conflicts with evidence, never by choosing arbitrarily.

## 10. Dataset state log

### 2026-11-20: Stage 0 baseline rebuild

No drafts were generated and no review decisions or fact statuses were changed.

- Checks run: `test_pipeline.py` (32/32 passed), `validate_facts.py`,
  `check_drafts.py`, `review_manifest.py status` and `sync --dry-run`
  (30 entries: 28 approved, 2 rejected, 0 unreviewed, 0 stale, 0 orphaned).
- `approved_train.jsonl` was not rebuilt: a fresh build was byte-identical
  to the existing file (22 examples).
- `final_train.jsonl` was rebuilt from `approved_train.jsonl` plus the three
  `BEHAVIOUR` examples from `train.jsonl`: 33 → 25 examples. The old file is
  in `archive/final_train.2026-11-18.jsonl`.
- Removed (8), because the current pipeline does not approve them:

  | Source fact | Question | Reason |
  |-------------|----------|--------|
  | FACT005 | Which notable bird group is found in Dandeli Wildlife Sanctuary? | Fact is `needs_review` |
  | FACT005 | Are hornbills found in Dandeli Wildlife Sanctuary? | Fact is `needs_review` |
  | FACT013 | What factors affect rafting operations in Dandeli? | Fact is `needs_review` |
  | FACT013 | Does rafting availability in Dandeli depend on river flow and permissions? | Fact is `needs_review` |
  | FACT014 | Which railway station is identified for reaching Dandeli? | Fact is `needs_review` (unresolved conflict, section 7) |
  | FACT014 | Can travellers use Alnavar Junction to reach Dandeli? | Fact is `needs_review` (unresolved conflict, section 7) |
  | FACT009 | What is notable about hornbill diversity in Kali Tiger Reserve? | Rejected in manifest (FACT009-9606af01) |
  | FACT010 | Is Syntheri Rocks a natural attraction in the Kali Tiger Reserve region? | Rejected in manifest (FACT010-a4b9ebb6) |

- The three behaviour examples kept their questions and answers; only their
  system prompt was migrated to the canonical prompt, and they gained
  `example_id`s (BEHAVIOUR001-2474be68, BEHAVIOUR002-51129a89,
  BEHAVIOUR003-89bb7516).

**Pending human action:**

- FACT009-9606af01 and FACT010-a4b9ebb6 were rejected with reviewer
  "Claude Code (data-quality pass)", not by a person. They need a fresh
  human re-review. Until then the rejections stand and both stay excluded.
- FACT005, FACT013 and FACT014 still have `approved` manifest entries. They
  are excluded only because the facts are `needs_review`; if a fact is set
  back to `verified` without a text change, those approvals take effect
  again with no new review. Re-review them when the facts are resolved.
- Behaviour examples are 3 of 25 (12%), the bottom of the 12–25% target.
  They have not been through the review manifest.
- `nirva_eval.json` overlaps the training data (4 of 6 questions are close
  to training questions). A separate `nirva_eval_v2.json` is planned; the
  existing file stays unchanged.

### 2026-11-20: Day 2 source audit

Only `raw_facts.json` and this file changed. No drafts were generated, and
no review decisions or training files were changed.

**Method.** The audit document proposing these changes quoted page text it
had not read. Its quotes came from AI-generated web-search summaries that mixed
official pages with third-party sites. Those quotes were not accepted as
evidence. Every claim was re-checked against the visible text of the cited
page, fetched directly on 2026-11-20. Hidden, embedded and alt-text content
was ignored.

| Audit item | Outcome | Evidence (visible text) |
|------------|---------|-------------------------|
| FACT013 wording | Superseded by **FACT026** (`needs_review`); FACT013 set to `rejected`, text unchanged | S5: "Pre-booking is advised, and slots are allocated based on dam water levels and forest department clearance." |
| FACT005 citation | Re-cited S4 → S2; stays `needs_review` (hornbills not on S2) | S2: "The sanctuary is a haven for diverse flora and fauna." |
| FACT014 | Unchanged: `needs_review`, conflict open (section 7) | S1 still: "Nearest Railway Station at Alnavar junction" |
| "S7" kalitigerreserve.org | **Not registered**: provenance not verified (section 1) | No official or Forest Department statement on the site |
| FACT020 Shiroli Peak | Added, `needs_review`. The audit's "located within the sanctuary" was dropped as unsupported. | S2: "Shiroli Peak offers panoramic views of the Western Ghats." |
| FACT021 Road distances | Added, `needs_review` | S1: "By road : Dharwad – 57 Kms, Hubballi – 72 Kms" |
| FACT022 Second largest | Added, `needs_review`, linked to the area conflict | S1: "This sanctuary is the second largest wildlife sanctuary of Karnataka." |
| FACT023 Kulgi Nature Camp | **Not added**: its only source is the unverified site, which also does not say who manages the camp | — |
| FACT024 Crocodile Park | **Not added**: not on S2, and not in S1's visible text | — |
| FACT025 Coracle rides | Added, `needs_review`. The audit's "traditional" was dropped as unsupported. | S2: river activities list including "Coracle rides" |

**IDs.** FACT023 and FACT024 were proposed but not added. They are reserved
and must never be reused. The fact base now holds 24 records: 16 `verified`,
7 `needs_review` and 1 `rejected`.

**Training data.** No change. New and `needs_review` facts have no drafts. A
verified fact enters training only after drafts are generated, reviewed and
approved.

**Pending human action:**

- Confirm or reject the candidates FACT020, FACT021, FACT025 and FACT026
  against their pages. FACT022 waits on the area conflict.
- FACT012 (`verified`, in training) says "designated stretches of the Kali
  River". S5 says "Rafting is conducted on regulated stretches of the Kali
  River". The meaning is close but the wording differs. Decide whether it
  needs a superseding fact.

### 2026-11-21: Day 3 targeted draft generation

Eight drafts were generated for the four verified facts that had no
examples: FACT016–FACT019. Nothing was approved, and the training files
were not rebuilt or changed.

- **Generator.** `generate_dataset.py` gained `--fact-id` (repeatable).
  Before generating anything, every target must exist, be `verified`, have
  exactly 2 question templates and be named only once. If any check fails,
  nothing is generated and the script exits with code 1. Two question
  templates were added for each of FACT016–FACT019.
- **Command.** `generate_dataset.py --fact-id FACT016 --fact-id FACT017
  --fact-id FACT018 --fact-id FACT019 --output data/new_drafts_day3.jsonl`
  produced exactly 8 drafts. Without `--fact-id` the generator would also
  have produced the 2 FACT009/FACT010 replacement questions; targeting kept
  them out.
- **Validation before appending.** `check_drafts.py` passed on the new file
  alone and on all 38 drafts together: answers match their facts verbatim,
  all use the canonical prompt, and no question or ID is duplicated. The
  advisory quality checks found no exact or near duplicates, no unsupported
  entities and no eval overlap.
- **Appended.** The 8 drafts were appended to `generated_drafts.jsonl`
  (30 → 38 lines). The first 30 lines are byte-identical to the Stage 0
  baseline. The temporary file was then removed.
- **Manifest.** `review_manifest.py sync` added 8 entries (30 → 38), all
  `unreviewed` with empty reviewer, date, notes and edit reason. The 30
  existing entries are unchanged. Totals: 28 approved, 2 rejected,
  8 unreviewed; 0 missing, 0 stale, 0 orphaned.

| Example ID | Source fact | Question |
|------------|-------------|----------|
| FACT016-df748a9d | FACT016 | What is the ideal time to visit Dandeli Wildlife Sanctuary? |
| FACT016-f3a81ec2 | FACT016 | Which months are recommended for visiting Dandeli Wildlife Sanctuary? |
| FACT017-ddcfadeb | FACT017 | What safety requirements apply to rafting trips in Dandeli? |
| FACT017-5cf16e40 | FACT017 | What does Karnataka Tourism require for all rafting trips? |
| FACT018-c4212e1c | FACT018 | Which is the nearest airport to Dandeli? |
| FACT018-864adcd3 | FACT018 | Which airport does the Uttara Kannada District Administration identify as nearest to Dandeli? |
| FACT019-8186c185 | FACT019 | What is considered the best way to spot wildlife in Dandeli Wildlife Sanctuary? |
| FACT019-bfc58db7 | FACT019 | What does Karnataka Tourism describe as the best way to spot wildlife in Dandeli? |

**Correction (same day, before any review).** Two questions were reworded.
The original versions were yes/no questions whose verbatim answers did not
start with "Yes", and FACT019's version asked whether safaris are
"offered", which FACT019 does not state.

| Old draft (removed) | Corrected draft |
|---------------------|-----------------|
| FACT017-326b6386 "Are safety equipment and river guides mandatory for rafting in Dandeli?" | FACT017-5cf16e40 "What does Karnataka Tourism require for all rafting trips?" |
| FACT019-f92ab739 "Are jeep safaris offered for wildlife viewing in Dandeli Wildlife Sanctuary?" | FACT019-bfc58db7 "What does Karnataka Tourism describe as the best way to spot wildlife in Dandeli?" |

A new question gives a new example ID (the ID hashes the question), so the
fix was a replacement:

1. The templates were updated.
2. The 2 corrected drafts were generated with `--fact-id FACT017 --fact-id FACT019`.
   The 2 unchanged questions were skipped as already present.
3. Each corrected draft was validated, then put in place of its old line in
   `generated_drafts.jsonl`. Only lines 34 and 38 changed.
4. The 2 old manifest entries were removed. They were `unreviewed` and had
   no review data. `sync` then added the 2 new entries as `unreviewed`.

All other drafts and manifest entries are unchanged. The answers are still
the fact text, word for word. Totals stay 38 drafts and 38 entries: 28
approved, 2 rejected, 8 unreviewed; 0 missing, 0 stale, 0 orphaned.

**Pending human action:**

- Review the 8 drafts. Keep or reject each one as a reviewer.
- After approvals, run `approved_dataset.py` and `prepare_final_dataset.py`
  in a separate, authorised step.

### 2026-11-22: Day 4 review and Day 5 dataset rebuild

**Day 4 (human review).** All 8 Day 3 drafts were approved by reviewer
`saish` on 2026-11-22. The manifest now holds 38 entries: 36 approved,
2 rejected, 0 unreviewed; 0 missing, 0 stale, 0 orphaned.

**Day 5 (rebuild).** Both datasets were rebuilt with the existing scripts,
which are unchanged since Stage 1. Each run was a `--dry-run` first, then
`--overwrite`. The review manifest, facts, drafts, `train.jsonl` and eval
data were not changed.

- `approved_train.jsonl`: 22 → **30** examples covering 16 verified facts.
  The first 22 records are byte-identical to the previous file. The 8 new
  ones are the Day 3 drafts for FACT016–FACT019. Of the 36 approved entries,
  6 were left out because their facts are not verified: FACT005 and FACT014
  (`needs_review`) and FACT013 (`rejected`), 2 each.
- `final_train.jsonl`: 25 → **33** examples, 30 knowledge plus the 3
  unchanged behaviour examples.
- Checks: every example ID is unique, every question is unique, there are no
  duplicate records, and all 33 use the one canonical prompt. Each knowledge
  example traces to a verified fact and an approved manifest entry with a
  matching content hash. Its answer equals the fact text; the 2 FACT006
  examples use the recorded reviewed edit instead.
- Tests: `run_all.py` passed every suite. The `test_golden` live checks
  confirm both files equal a fresh rebuild.

**Pending human action:**

- Behaviour examples are now 3 of 33 (9%), below the 12–25% target.
  `dataset_report.py` flags this. More behaviour examples are needed before
  training.
- FACT020, FACT021, FACT025 and FACT026 are verified but have no question
  templates or drafts.
- Earlier items still open: re-review of FACT009-9606af01 and
  FACT010-a4b9ebb6; FACT005, FACT014 and FACT022 decisions; FACT012
  wording; `nirva_eval_v2.json`.

### 2026-11-22: Stage 7 — behaviour review workflow and FACT020–FACT026 drafts

No example was approved and `final_train.jsonl` was not rebuilt. The
decisions in `review_manifest.json` were not changed. `train.jsonl`,
`raw_facts.json` and `nirva_eval.json` were not changed.

**7A — Behaviour review workflow (section 6.9).**

- New: `check_behaviour.py`, `data/behaviour_drafts.jsonl` and
  `data/behaviour_manifest.json`.
- Changed: `prepare_final_dataset.py` gained `--behaviour-source`, with
  `train` as the default and `approved` as the new option. `pipeline_common.py`
  gained the paths and the ID pattern.
- The 3 existing behaviour examples were copied from `train.jsonl` with the
  same questions, answers, IDs (BEHAVIOUR001-2474be68, BEHAVIOUR002-51129a89,
  BEHAVIOUR003-89bb7516) and hashes, and the canonical prompt. They are
  `unreviewed` in the behaviour manifest.
- The default build is unchanged and byte-identical to the current
  `final_train.jsonl`. `--behaviour-source approved` refuses to build until a
  person approves behaviour examples.

**7B — Drafts for FACT020, FACT021, FACT025 and FACT026.**

- Command: `generate_dataset.py --fact-id FACT020 --fact-id FACT021 --fact-id FACT025 --fact-id FACT026`.
  It produced exactly 8 drafts, which passed `check_drafts.py` (alone and
  with all 46 drafts) and the quality checks: no duplicates, no unsupported
  entities and no eval overlap.
- Drafts appended: 38 → 46. Manifest synced: 46 entries (36 approved,
  2 rejected, 8 unreviewed).
- Answers are each fact's text, word for word, so the source attribution
  ("Karnataka Tourism states/lists…", "The Uttara Kannada District
  Administration lists…") and FACT026's conditional wording ("allocated
  based on dam water levels and forest department clearance") are kept.
- FACT021's source date (S1 page last updated 26.12.2022) is recorded in
  the `notes` of both FACT021 manifest entries for the reviewer.

| Example ID | Question |
|------------|----------|
| FACT020-84d82970 | What does Karnataka Tourism say about Shiroli Peak? |
| FACT020-858ea047 | What kind of views does Shiroli Peak offer? |
| FACT021-f60a8705 | How far is Dandeli Wildlife Sanctuary from Dharwad by road? |
| FACT021-de193cc2 | What is the road distance from Hubballi to Dandeli Wildlife Sanctuary? |
| FACT025-d951882c | Where can visitors take coracle rides in Dandeli Wildlife Sanctuary? |
| FACT025-3a791613 | What does Karnataka Tourism say about coracle rides in Dandeli Wildlife Sanctuary? |
| FACT026-9001c5ad | How are white-water rafting slots in Dandeli allocated? |
| FACT026-1f2e9305 | What do rafting slot allocations in Dandeli depend on? |

**7C — Evaluation.** `nirva_eval.json` was not changed. A proposal for
`nirva_eval_v2.json` was prepared in the Stage 7 report; no file has been
created.

**Pending human action:**

- Review the 8 FACT020–FACT026 drafts. FACT021 and FACT026 are
  time-sensitive.
- Review the 3 behaviour examples in `behaviour_manifest.json`. Then decide
  whether to switch the default to `--behaviour-source approved`, and whether
  to add the 5 behaviour examples proposed on Day 6.
- Approve or adjust the `nirva_eval_v2.json` proposal.
- Rebuild `approved_train.jsonl` and `final_train.jsonl` only after these
  reviews.

### 2026-11-23: Stage 7 review decisions applied

Decisions were recorded with `review_manifest.py set`, reviewer `saish`,
dated 2026-11-23. No dataset was rebuilt.

- **Knowledge, approved (6):** FACT020-84d82970, FACT020-858ea047,
  FACT025-d951882c, FACT025-3a791613, FACT026-9001c5ad and FACT026-1f2e9305.
  Their text and hashes are unchanged from the review packet.
- **Knowledge, left unreviewed (2):** FACT021-f60a8705 and
  FACT021-de193cc2. Their source page was last updated 26.12.2022 and needs
  re-verifying before approval.
- **Behaviour, approved (2):** BEHAVIOUR002-51129a89 and
  BEHAVIOUR003-89bb7516.
- **Behaviour, corrected (1):** BEHAVIOUR001-2474be68. The answer
  > I don't have verified current pricing information. Fees may vary by activity and operator. Please confirm the price with the relevant activity provider before booking.

  became
  > I don't have verified current pricing information. Please confirm the current price with the relevant activity provider before booking.

  The removed sentence was an unsupported general claim.
  - The question is unchanged, so the example ID stays
    `BEHAVIOUR001-2474be68`. The content hash changed from
    `a5a0036f8060bf7d` to `e922c582ed4ed74d`.
  - The entry was never approved, so no approval was carried over.
    `sync` refreshed it and it stays **unreviewed**. Its manifest `notes`
    record the old hash and the reason.
  - `test_behaviour.py` lists this as a recorded correction. Any other
    change to the migrated examples still fails.

**Resulting state:**

- Knowledge manifest: 46 entries; 42 approved, 2 rejected, 2 unreviewed.
- Behaviour manifest: 3 entries; 2 approved, 1 unreviewed.
- `approved_train.jsonl` (30) and `final_train.jsonl` (33) are now out of
  date. A rebuild would give 36 knowledge examples plus the 2 approved
  behaviour examples. The two `test_golden` "equals a fresh rebuild" checks
  report this until the authorised rebuild.

**Pending human action:**

- Review the corrected BEHAVIOUR001.
- Re-verify FACT021 against its source.
- Authorise the rebuild.

### 2026-11-23: Final dataset reconciliation and rebuild

No review decisions, facts, drafts, tests, `train.jsonl` or eval data were
changed.

**Reconciliation.**

- The knowledge manifest has 42 approved entries. 36 are selected; 6 are
  excluded **only** because their facts are not `verified`:
  - FACT005-855c13c8 and FACT005-cd60f414 (`needs_review`: hornbills are not on the cited page);
  - FACT013-049cd50e and FACT013-1a2fbb53 (`rejected`, superseded by FACT026);
  - FACT014-5313cdcc and FACT014-c0c6ca12 (`needs_review`: railway-station conflict).
- None is excluded for a stale hash, a missing draft, an answer mismatch, a
  missing reviewer or a duplicate. This is the documented rule (section 4;
  section 6.4; `approved_dataset.py`), not a defect. Each build prints a
  warning naming them.
- The FACT005 and FACT014 approvals stay dormant: they would take effect if
  their facts were re-verified without a text change.
- Behaviour: BEHAVIOUR002 and BEHAVIOUR003 are approved and pass
  `check_behaviour.py`. BEHAVIOUR001 (corrected) is unreviewed and excluded.
  FACT021 is unreviewed and excluded.

**Rebuild.** Each run was a `--dry-run` first, then `--overwrite`.

- `approved_train.jsonl`: 30 → **36**. The previous 30 records are unchanged;
  the 6 new ones are FACT020, FACT025 and FACT026 (×2 each).
- `final_train.jsonl`: 33 → **38**, made of 36 knowledge and 2 behaviour
  examples (BEHAVIOUR002-51129a89, BEHAVIOUR003-89bb7516), built with the
  default approved behaviour source.
- Checks:
  - every record has valid JSONL with CRLF line endings, a valid message
    structure and the canonical prompt;
  - every ID matches `make_example_id`, and every hash matches its
    approved manifest entry;
  - there are no duplicate IDs, questions or records;
  - no approved, eligible example is missing.
- Coverage: 19 of 20 verified facts. FACT021 is not covered.
- `run_all.py`: 278/278 passed. The `test_golden` live checks reproduce both
  files byte for byte.

**Open before or alongside training:**

- Behaviour share is 2/38 (5%), below the 12–25% target.
- Eval v1 Q1 and Q5 are leaked; eval v2 is still a proposal.
- `validation.jsonl` is empty.
- FACT021 needs re-verification, and BEHAVIOUR001 needs review.

### 2026-11-23: Day 8 — behaviour completion, eval v2, Experiment 1 preparation

No facts, knowledge decisions, `train.jsonl` or eval v1 were changed. No
training was run.

**Behaviour.**

- BEHAVIOUR001 (corrected answer) was approved; its correction note was kept.
- BEHAVIOUR004–008 were added as drafts: identity, live weather,
  accommodation recommendation, injury response and unauthorised entry.
  They are BEHAVIOUR004-50ae336f, -005-28946a31, -006-025628b3,
  -007-d28829c7 and -008-c9797265.
- Review of all six:
  - `check_behaviour.py`: 0 errors, 0 warnings;
  - no near-duplicates, and no overlap with eval v1 or v2;
  - manual content and safety review passed. BEHAVIOUR007 contains no
    emergency numbers, treatment steps or diagnosis, and puts getting help
    first.
- The candidate text was supplied by the project owner. Approvals are
  recorded under reviewer `saish` on the owner's instruction, with the
  review provenance in each entry's `notes`.
- Behaviour manifest: 8 entries, all approved.

**Validation.** No split (section 6.10).

**Evaluation v2.** Created `nirva_eval_v2.json` and
`nirva_eval_v2_grading.json` exactly as in
`docs/reviews/nirva_eval_v2_proposal.md`: the same 11 questions,
categories and Q10 safety wording.

**Rebuild.**

- `approved_train.jsonl` is unchanged (36).
- `final_train.jsonl`: 38 → **44** (36 knowledge + 8 behaviour, 18.18%). All
  IDs, hashes, approvals and prompts were verified against both manifests,
  with no duplicates or omissions.

**Experiment 1 prepared, not run.**

- New: `ai/training/finetune_lora.py` and `ai/experiments/exp1/config.json`.
- The pre-flight dry run passes. The probe measured 2.8 GiB peak memory,
  1.7 s per forward and backward pass, and about 3–4 minutes estimated for
  the full run.
- Tests: `test_eval_v2.py` and `test_finetune_preflight.py` were added to
  `run_all.py`.

**Pending:**

- Authorisation to launch Experiment 1.
- An evaluation script that runs eval v2 with the trained adapter
  (`ai/evaluation/baseline.py` only evaluates base models on v1).
- FACT021 re-verification.
