---
name: classification-metric-evidence-audit
description: Reconcile reported classification confusion counts and precision, recall, F1 against explicit finite synthetic truth/prediction pairs and declared labels. Use for local metric evidence audits with explicit rounding and zero-denominator policy, including requested micro or strict macro aggregates. Not for training or inference.
---

# Classification metric evidence audit

Audit one explicit, synthetic, single-label classification dataset without modifying it.

1. Obtain a user-approved local JSON file with finite paired truth and prediction labels, complete declared label set, precision, rounding, zero-denominator policy and explicit average list. Ask for missing policy or evidence instead of guessing. Do not request or process private, medical or patient records. See [schema.md](schema.md) and [examples/complete.json](examples/complete.json).
2. Inspect the helper and run `python3 "${CLAUDE_SKILL_DIR}/scripts/audit.py" "/path/to/input.json"` on the authorized file. No network, model training, shell interpolation of contents, or source edits. Review the output locally; never upload pair data.
3. Report the confusion matrix with declared label order (rows truth, columns prediction), exact one-vs-rest counts, reduced rational metrics, rounded expected and claimed values, and individual findings. Do not silently omit labels with undefined metrics from macro averages.
4. Respect the exit status: PASS means all requested claims match; FAIL means a valid claim contradicts the recomputation; REVIEW means missing claims without contradictions; INVALID means invalid/unreadable/observably changing input. A FAIL takes precedence over missing REVIEW claims. Summarize which claims need corrections or missing evidence; not dataset quality or model correctness.

All metrics are ratios from 0 to 1, not percentages. F1 is computed directly from integer counts, not rounded precision/recall. No support for multilabel, sample weighting, normalization, confidence calibration, or source inference. The local parser rejects malformed files, duplicate keys and unknown labels. Use the native tests in [tests/test_audit.py](tests/test_audit.py) to check the helper on synthetic examples. No live Claude session execution is claimed.
