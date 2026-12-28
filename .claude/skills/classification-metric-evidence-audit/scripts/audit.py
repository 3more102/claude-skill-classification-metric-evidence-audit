#!/usr/bin/env python3
"""Audit explicit single-label classification metric evidence; stdlib, local only."""
import argparse
import json
import os
import re
import stat
import sys
from collections import Counter
from fractions import Fraction

MAX_BYTES = 512 * 1024
METRICS = ("precision", "recall", "f1")
COUNTS = ("tp", "fp", "fn", "tn")
MODES = ("half_even", "half_up", "truncate")
STATUSES = ("PASS", "FAIL", "REVIEW")
EXIT = {"PASS": 0, "FAIL": 1, "REVIEW": 2, "INVALID": 3}


class Invalid(ValueError):
    pass


def signature(s):
    return (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def read_stable(path):
    """Reject symlinks/nonregular input; bound reads; detect observed file change."""
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
        raise Invalid("platform lacks required POSIX file flags")
    pre = os.stat(path, follow_symlinks=False)
    if not stat.S_ISREG(pre.st_mode) or pre.st_size > MAX_BYTES:
        raise Invalid("input must be a bounded regular file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if signature(pre) != signature(before):
            raise Invalid("input changed before read")
        parts, remaining = [], MAX_BYTES + 1
        while remaining:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            parts.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(parts)
        after = os.fstat(fd)
        final = os.stat(path, follow_symlinks=False)
        if len(raw) > MAX_BYTES or len(raw) != before.st_size or signature(before) != signature(after) or signature(after) != signature(final):
            raise Invalid("input changed during read")
        return raw.decode("utf-8", errors="strict")
    finally:
        os.close(fd)


def object_pairs(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise Invalid("duplicate JSON key")
        obj[key] = val
    return obj


def parse_integer(s):
    if len(s) > 12:
        raise Invalid("integer literal too long")
    return int(s)


def reject_numeric(_):
    raise Invalid("floating or nonfinite JSON number not permitted")


def exact_keys(obj, required, optional=()):
    if type(obj) is not dict or not set(required) <= obj.keys() or not obj.keys() <= set(required) | set(optional):
        raise Invalid("missing or unexpected object fields")


def label_ok(label):
    return type(label) is str and 1 <= len(label) <= 80 and not any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in label)


def metric_claim(value, precision):
    if value is None:
        return
    pattern = r"[01]" if precision == 0 else r"[01]\.[0-9]{" + str(precision) + r"}"
    if type(value) is not str or re.fullmatch(pattern, value) is None or Fraction(value) > 1:
        raise Invalid("metric claim must be fixed-precision ratio string or null")


def bounded_int(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def parse(data):
    exact_keys(data, ("labels", "pairs", "precision", "rounding", "zero_denominator", "averages"), ("claims", "aggregate_claims"))
    labels, pairs = data["labels"], data["pairs"]
    digits, rounding, zero = data["precision"], data["rounding"], data["zero_denominator"]
    averages = data["averages"]
    if type(labels) is not list or not 1 <= len(labels) <= 32 or not all(label_ok(x) for x in labels) or len(set(labels)) != len(labels):
        raise Invalid("labels must be distinct bounded strings")
    if type(pairs) is not list or not 1 <= len(pairs) <= 2000:
        raise Invalid("pairs must be a nonempty bounded array")
    if not bounded_int(digits, 0, 8) or rounding not in MODES or zero not in ("zero", "undefined"):
        raise Invalid("invalid precision, rounding, or zero denominator policy")
    if type(averages) is not list or any(x not in ("micro", "macro") for x in averages) or len(averages) != len(set(averages)):
        raise Invalid("averages must be explicit unique micro/macro list")
    for item in pairs:
        exact_keys(item, ("truth", "prediction"))
        if item["truth"] not in labels or item["prediction"] not in labels:
            raise Invalid("pair label not declared")
    rows = data.get("claims", [])
    if type(rows) is not list or len(rows) > len(labels):
        raise Invalid("invalid claims array")
    claims = {}
    for row in rows:
        exact_keys(row, ("label",), COUNTS + METRICS)
        name = row["label"]
        if name not in labels or name in claims:
            raise Invalid("unknown or duplicate label claim")
        for k in COUNTS:
            if k in row and not bounded_int(row[k], 0, len(pairs)):
                raise Invalid("count claim must be bounded integer")
        for k in METRICS:
            if k in row:
                metric_claim(row[k], digits)
        claims[name] = row
    aggregates = data.get("aggregate_claims", {})
    exact_keys(aggregates, (), averages)
    for item in aggregates.values():
        exact_keys(item, (), METRICS)
        for claim in item.values():
            metric_claim(claim, digits)
    return labels, pairs, digits, rounding, zero, averages, claims, aggregates


def ratio(a, b, zero):
    if b:
        return Fraction(a, b)
    return Fraction(0) if zero == "zero" else None


def rates(tp, fp, fn, zero):
    return {
        "precision": ratio(tp, tp + fp, zero),
        "recall": ratio(tp, tp + fn, zero),
        "f1": ratio(2 * tp, 2 * tp + fp + fn, zero),
    }


def rounded(value, digits, mode):
    if value is None:
        return None
    scale = 10 ** digits
    q, rem = divmod(value.numerator * scale, value.denominator)
    double = 2 * rem
    if mode != "truncate" and (double > value.denominator or (double == value.denominator and (mode == "half_up" or q % 2))):
        q += 1
    if not digits:
        return str(q)
    return f"{q // scale}.{q % scale:0{digits}d}"


def conclusion(expected, claims, key):
    if key not in claims:
        return {"expected": expected, "claimed": None, "present": False, "status": "REVIEW"}
    return {"expected": expected, "claimed": claims[key], "present": True,
            "status": "PASS" if claims[key] == expected else "FAIL"}


def metric_result(value, claims, key, digits, mode):
    result = conclusion(rounded(value, digits, mode), claims, key)
    result["exact"] = None if value is None else {"numerator": value.numerator, "denominator": value.denominator}
    return result


def audit(data):
    labels, pairs, digits, mode, zero, averages, claims, aggregates = parse(data)
    matrix = Counter((x["truth"], x["prediction"]) for x in pairs)
    t_count = Counter(x["truth"] for x in pairs)
    p_count = Counter(x["prediction"] for x in pairs)
    n = len(pairs)
    rows, values, totals, findings = [], [], Counter(), Counter()
    for label in labels:
        tp = matrix[label, label]
        fp, fn = p_count[label] - tp, t_count[label] - tp
        tn = n - tp - fp - fn
        counts = dict(zip(COUNTS, (tp, fp, fn, tn)))
        totals.update(counts)
        claim = claims.get(label, {})
        raw = rates(tp, fp, fn, zero)
        values.append(raw)
        count_report = {k: conclusion(v, claim, k) for k, v in counts.items()}
        metric_report = {k: metric_result(v, claim, k, digits, mode) for k, v in raw.items()}
        findings.update(x["status"] for x in (*count_report.values(), *metric_report.values()))
        rows.append({"label": label, "counts": count_report, "metrics": metric_report})
    aggregate_report = {}
    for average in averages:
        if average == "micro":
            raw = rates(totals["tp"], totals["fp"], totals["fn"], zero)
        else:
            # Strict macro: do not silently omit classes with undefined metrics.
            raw = {k: (None if any(x[k] is None for x in values)
                       else sum((x[k] for x in values), Fraction(0)) / len(labels)) for k in METRICS}
        aggregate_report[average] = {k: metric_result(v, aggregates.get(average, {}), k, digits, mode) for k, v in raw.items()}
        findings.update(x["status"] for x in aggregate_report[average].values())
    status = "FAIL" if findings["FAIL"] else "REVIEW" if findings["REVIEW"] else "PASS"
    return {"status": status, "sample_count": n, "labels": labels, "precision": digits,
            "rounding": mode, "zero_denominator": zero, "averages": averages,
            "confusion_matrix": [[matrix[t, p] for p in labels] for t in labels],
            "rows": rows, "aggregates": aggregate_report,
            "findings": {k: findings[k] for k in STATUSES}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="synthetic JSON file, bounded regular local file")
    args = parser.parse_args(argv)
    try:
        data = json.loads(read_stable(args.input), object_pairs_hook=object_pairs,
                          parse_int=parse_integer, parse_float=reject_numeric, parse_constant=reject_numeric)
        report = audit(data)
    except (Invalid, ValueError, TypeError, OSError, UnicodeError, RecursionError):
        # Keep malformed data and paths out of diagnostic output.
        report = {"status": "INVALID", "error": "invalid, unreadable, or changed input"}
    print(json.dumps(report, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return EXIT[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
