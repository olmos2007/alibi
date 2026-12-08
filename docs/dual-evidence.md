# Experimental dual evidence mode

Two local model requests receive the same document and pre-document entity registry,
but use different extraction instructions. They do not see each other's answers.
The secondary pass works evidence-first. The existing validator checks each
independently. Matching normalized candidates on a source line count only once.
Conflicting valid candidates on that line are held; a verified candidate unique to
one engine may be retained. No field splicing, third-model vote, or new finding
writer. All retained candidates are normalized again and the existing Relate /
Cypher engine remains responsible for findings. Rejected candidates enter Quarantine.

From a local machine with the two installed models:
```sh
# Set ALIBI_LLM_MODEL=qwen2.5:7b in your environment if using that primary.
# Secondary defaults to llama3.1:8b; override with ALIBI_DUAL_SECONDARY_MODEL.
python -m alibi build --source dual --out dual-case.rl --cache data/dual_extracted
python -m alibi detect --case dual-case.rl
python -m alibi eval --dual --cache data/dual_extracted
python -m alibi check --case dual-case.rl
python -m alibi add --dual --case dual-case.rl new.txt
```
The secondary may use a separate local server via ALIBI_DUAL_SECONDARY_URL and
ALIBI_DUAL_SECONDARY_API. Calls are sequential; this avoids requiring two
simultaneous inferences. A server failure stops processing; no demo/reference
fallback. Dual caches store both raw responses and source/prompt hashes. Replay
with build --source dual-cache and the same cache directory. Use a new output
file; do not overwrite the submitted demo case. Keep extraction caches private
when they contain real records.

Experimental limitations: source-line grouping can abstain on legitimate
multiple interpretations of one line or miss duplicates with different spans.
Different model names do not prove independent errors. Conflicting entity IDs and candidates referring to them are held/excluded rather than guessed. No field-level fusion, deterministic parser,
or measured accuracy improvement is claimed. Compare both single-model
baselines and dual mode on identical inputs, record strict F1, admission,
contradiction recall, false findings and elapsed time before enabling by default.
The existing demo benchmark is synthetic and is not independent validation.

AI-assisted implementation: ChatGPT. Existing single-model defaults unchanged.

The Streamlit Add evidence panel also offers an opt-in dual checkbox. Use a separate case file.

To compare the existing stored neutral-prompt model outputs without running Ollama:

```sh
python -m scripts.replay_dual --first data/extracted/qwen2.5_7b_p2db7c2f4 --second data/extracted/llama3.1_8b_p2db7c2f4 --out dual-replay.json
```

This replays both old outputs with the reconciliation algorithm. Both were produced using the old identical neutral prompt; this does not measure the new evidence-first prompt. The new live dual mode still requires a separate benchmark.

GitHub Actions runs this stored-output comparison on relevant pull requests. See the `dual stored-output replay` workflow and its JSON artifact. The workflow does not download or run new LLMs. The CLI refuses to overwrite the default demo case in a dual build.

### Reliability revision

Competing candidates are grouped by source line **and** event/relation kind, so different facts in the same line no longer automatically veto each other. Same-kind disagreements still abstain. This is experimental; it can also admit wrong classifications and must be measured. Evaluation now includes `events_admitted_strict` (precision/recall/F1 against all reference events, using only graph-admitted candidates). It also gives an admitted candidate priority over a held duplicate in matching. These scoring changes require re-running all baselines, not comparing only against old numbers.

An optional trusted local adapter may return a `route: deterministic` bundle (one structured-parser output in `primary`, empty `secondary`, parser version in metadata). Such data follows the same normalizer, literal quote checks, Quarantine and graph writer. It is labeled deterministic, not a dual LLM run. No proprietary parser is included in this public branch.

### Fresh model smoke comparison

`python -m scripts.benchmark_dual_live --out live-dual-smoke` runs Qwen alone, Llama alone and the actual live dual mode against the same declared four demo documents (08, 09, 16, 18), with separate new caches. `--full` uses all demo documents. The subset reports only expected findings whose document prefixes are present; other context can still be missing. Neither the subset nor the synthetic full case is independent validation. The runner records completion/failure, runtime and admitted-event metrics; the experimental gate is diagnostic only. CI executes the subset with actual local Ollama models. No result is claimed until that run completes.

### Source-first constrained extraction

`python -m alibi build --source anchored --out anchored-case.rl --cache data/anchored_extracted` uses one local native Ollama structured-output request. The model identifies fields and numbered source spans; Python copies exact evidence, rejects invalid span bounds and disallows silent truncation. All candidates pass the same independent validator and graph writer. Evaluate with `python -m alibi eval --dual --cache data/anchored_extracted`; the envelope is shared, not a two-model run. This experimental mode intentionally refuses long documents and non-native endpoints. JSON schema controls shape, not semantics, and no accuracy improvement is claimed without measurement. The default extraction path and demo remain unchanged.

The separate `fresh anchored extraction smoke` CI workflow runs each model independently and uploads its results and partial cache. The earlier repeated four-pass live dual workflow is manual-only to avoid repeatedly consuming CPU on every PR update. The new benchmark has not yet established a quality or speed improvement.

### Anchored v2: isolated source-span failures

The v1 live run failed on an invalid source span (Qwen) and a request timeout (Llama). v2 constrains endpoints to actual nonblank line numbers, rejects bad spans individually without guessing, keeps the full raw model reply and records the rejection count. The benchmark checkpoints per document and continues after model errors; missing documents reduce event recall and prevent graph-finding scoring. Request timeouts become explicit LLMError exceptions. The duplicated schema text is removed from the prompt; speed and accuracy gains still require measurement. No changes to the stable submission.

### Anchored v3: bounded work units

Extract at most 12 target lines per request, with explicit header/neighbor context and global line numbers. Restrict admissible starting lines to the target, limit known entity context to names found in the document, halve failed windows down to four lines, and checkpoint every request. An unresolved window blocks the document instead of silently claiming completeness. Per-request output and timeout budgets are smaller; total runtime is not guaranteed to decrease. The v2 live benchmark had 0/22 strict admitted matches for both models; these changes require new measurements. The loopback compatibility regression for `.localhost` was corrected without accepting fake `127.*` hostnames.
