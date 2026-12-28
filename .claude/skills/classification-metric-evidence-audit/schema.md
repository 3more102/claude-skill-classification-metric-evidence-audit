# Exact input and output contract

Input: UTF-8 JSON object, no duplicate keys, floating JSON numbers, nonfinite constants or unknown fields. Maximum size 512 KiB, 1–32 distinct literal labels, each 1–80 Unicode code points (no C0 controls or unpaired surrogates), 1–2,000 pairs. Paths must address regular local files; the reader uses POSIX no-follow/nonblocking open (final path component), bounded bytes, and pre/open/post/final stat identity, mode, size, mtime and ctime checks. This detects observed changes, not a guarantee against adversarial filesystem rewrites; do not audit actively written files. Python 3.10+ POSIX.

| Required key | Meaning |
|---|---|
| labels | ordered array of literal distinct strings |
| pairs | array of objects with exactly `truth`, `prediction`, both declared labels |
| precision | integer 0–8 decimal digits |
| rounding | `half_even`, `half_up`, or `truncate` |
| zero_denominator | `zero` returns rational 0; `undefined` returns null |
| averages | unique list containing only `micro` and/or `macro`; empty list requests neither |

Optional `claims` array: each object requires `label` and may contain `tp`, `fp`, `fn`, `tn`, `precision`, `recall`, `f1`. Counts are integers 0..sample_count; booleans disallowed. Unknown or repeated label claims are INVALID. Each metric claim is null or a ratio string 0..1 with exactly the declared digits (precision 0: "0"/"1", precision 2: "0.00"/"1.00", etc.). Omitted claim fields are REVIEW, not inferred. A present null passes only when metric is undefined. Malformed claim is INVALID; well-formed but wrong claim is FAIL.

Optional `aggregate_claims`: object with requested average names as keys and partial metric objects as values. Any unrequested aggregate is INVALID.

For each class: TP=truth and prediction equal class; FP=prediction class but truth differs; FN=truth class but prediction differs; TN=neither. Precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN). Micro computes metrics from summed TP/FP/FN. Macro averages each exact per-class metric over all declared classes and is undefined per metric if any contributing class is undefined. No silently dropping absent labels. Output exact reduced rational and rounded string (or null if undefined). The rounding choices apply only at final output, not intermediate rates.

Output: one deterministic JSON document, rows in input label order, confusion matrix indexed truth then prediction, per-claim `present`, `claimed`, `expected`, `status`; metrics also `exact` with integer numerator/denominator or null. Counts in `findings` refer to individual requested claim fields (seven per class and three per requested average). FAIL takes precedence over REVIEW. No mismatch means PASS only if all requested claims present and match. Exit 0 PASS, 1 FAIL, 2 REVIEW, 3 INVALID. INVALID returns generic error without path or input content; valid result names are literal labels only, no source text beyond labels.
