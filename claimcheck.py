"""Check structured claims against a CSV of experimental summaries."""

import argparse
import csv
import json
import operator
import re
import sys
from collections import defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from claimcheck_html import render_html


FIELDS = {"metric", "group", "value", "unit"}
CLAIM_FIELDS = FIELDS | {"id", "where", "kind", "baseline", "op", "tolerance"}
OPS = {"=": operator.eq, ">": operator.gt, "<": operator.lt,
       ">=": operator.ge, "<=": operator.le}
STATUSES = ("supported", "contradicted", "missing", "ambiguous",
            "unit_mismatch", "undefined")
# Scales relative to one canonical unit per dimension.
UNITS = {
    "%": ("ratio", Fraction(1, 100)), "ratio": ("ratio", 1),
    "s": ("time", 1), "ms": ("time", Fraction(1, 1000)),
    "us": ("time", Fraction(1, 1000000)),
    "kg": ("mass", 1), "g": ("mass", Fraction(1, 1000)),
    "mg": ("mass", Fraction(1, 1000000)),
}


def number(value, field):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(f"{field}: expected a finite decimal number")
    if isinstance(value, str) and not re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
        raise ValueError(f"{field}: invalid number {value!r}")
    try:
        decimal = Decimal(value)
    except ArithmeticError:
        raise ValueError(f"{field}: invalid number {value!r}") from None
    if (not decimal.is_finite() or abs(decimal.as_tuple().exponent) > 1000
            or len(decimal.as_tuple().digits) > 1000):
        raise ValueError(f"{field}: non-finite or oversized number")
    return Fraction(decimal)


def display(value):
    # Keep comparisons exact. Mark rounded output, including recurring decimals.
    with localcontext() as ctx:
        ctx.prec = 16
        d = Decimal(value.numerator) / Decimal(value.denominator)
        return ("" if Fraction(d) == value else "~") + str(d)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_evidence(path):
    index = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = [s.strip() for s in next(reader, [])]
        if not FIELDS.issubset(header) or "" in header or len(set(header)) != len(header):
            raise ValueError("CSV needs unique, nonempty headers including group, metric, value, unit")
        conditions = [name for name in header if name not in FIELDS]
        for cells in reader:
            line = reader.line_num
            if not cells:
                continue
            if len(cells) != len(header):
                raise ValueError(f"CSV line {line}: wrong field count")
            row = dict(zip(header, (v.strip() for v in cells)))
            if not row["group"] or not row["metric"]:
                raise ValueError(f"CSV line {line}: empty group or metric")
            if row["value"]:
                number(row["value"], f"CSV line {line}")
            index[row["metric"], row["group"]].append({"line": line, "row": row})
    return index, conditions


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() == value


def normalize(raw, conditions):
    if not isinstance(raw, dict):
        raise ValueError("expected a JSON object")
    extra = raw.keys() - CLAIM_FIELDS
    if extra:
        raise ValueError(f"unknown fields: {sorted(extra)}")
    claim = {"where": {}, "op": "=", "kind": "value", "tolerance": 0, **raw}
    for name in ("id", "group", "metric", "unit", "kind", "op"):
        if not label(claim.get(name)):
            raise ValueError(f"{name}: expected a nonempty trimmed string")
    if claim["kind"] not in ("value", "delta", "relative", "pp") or claim["op"] not in OPS:
        raise ValueError("invalid kind or op")
    if claim["kind"] == "value":
        if "baseline" in claim:
            raise ValueError("value claims cannot specify baseline")
    elif not label(claim.get("baseline")) or claim["group"] == claim["baseline"]:
        raise ValueError("comparison needs a distinct baseline group")
    where = claim["where"]
    if not isinstance(where, dict) or any(k not in conditions or not label(v)
                                          for k, v in where.items()):
        raise ValueError(f"where needs string values and keys from {conditions}")
    target = number(claim.get("value"), "value")
    tolerance = number(claim["tolerance"], "tolerance")
    if tolerance < 0 or (tolerance and claim["op"] != "="):
        raise ValueError("tolerance must be nonnegative and applies only to equality")
    claim["value"], claim["tolerance"] = str(claim["value"]), str(claim["tolerance"])
    return claim, target, tolerance


class Finding(Exception):
    def __init__(self, status, reason):
        self.status = status
        super().__init__(reason)


def convert(row, unit):
    source = row["unit"]
    dim, scale = UNITS.get(source, (("literal", source), 1))
    destination, divisor = UNITS.get(unit, (("literal", unit), 1))
    if dim != destination:
        raise Finding("unit_mismatch", f"Cannot convert {source} to {unit}.")
    return number(row["value"], "value") * scale / divisor


def compute(claim, rows):
    kind, unit = claim["kind"], claim["unit"]
    current = rows["group"]
    if kind == "value":
        return convert(current, unit)
    base = rows["baseline"]
    if kind == "pp":
        if unit != "pp":
            raise Finding("unit_mismatch", "Percentage-point changes require pp.")
        return convert(current, "%") - convert(base, "%")
    if kind == "relative":
        if unit != "%":
            raise Finding("unit_mismatch", "Relative changes require %.")
        before = convert(base, base["unit"])
        after = convert(current, base["unit"])
        if before <= 0:
            raise Finding("undefined", "Relative change requires a positive baseline.")
        return 100 * (after - before) / before
    if any(u in ("ratio", "%", "pp") for u in (unit, current["unit"], base["unit"])):
        raise Finding("unit_mismatch", "For rates use pp or relative, not delta.")
    return convert(current, unit) - convert(base, unit)


def evaluate(claim, target, tolerance, index, conditions):
    evidence = {}
    rows = {}
    result = {"claim": claim, "evidence": evidence, "observed": None}
    for role in ("group", "baseline"):
        if role not in claim:
            continue
        candidates = index.get((claim["metric"], claim[role]), [])
        evidence[role] = [item for item in candidates if all(
            item["row"][k] == v for k, v in claim["where"].items())]
    try:
        for role, matches in evidence.items():
            name = claim[role]
            if not matches:
                raise Finding("missing", f"No matching row for {role} {name}.")
            if len(matches) > 1:
                raise Finding("ambiguous", f"{len(matches)} rows for {name}; narrow the conditions.")
            row = matches[0]["row"]
            if not row["value"] or not row["unit"] or any(not row[k] for k in conditions):
                raise Finding("missing", f"Incomplete evidence for {name}.")
            rows[role] = row
        if "baseline" in rows:
            differences = [k for k in conditions if rows["group"][k] != rows["baseline"][k]]
            if differences:
                raise Finding("missing", "No comparable baseline: different " + ", ".join(differences) + ".")
        observed = compute(claim, rows)
    except Finding as issue:
        return dict(result, status=issue.status, reason=str(issue))
    result["observed"] = display(observed)
    ok = (abs(observed - target) <= tolerance if claim["op"] == "="
          else OPS[claim["op"]](observed, target))
    reason = "Matches the claim." if ok else "Outside the claimed constraint."
    if not ok and claim["kind"] in ("pp", "relative"):
        other = "pp" if claim["kind"] == "relative" else "relative"
        unit = "pp" if other == "pp" else "%"
        try:
            alt = compute(dict(claim, kind=other, unit=unit), rows)
        except Finding:
            pass
        else:
            reason += f" The {other} change is {display(alt)} {unit}."
    return dict(result, status="supported" if ok else "contradicted", reason=reason)


def check(csv_path, claims_path):
    index, conditions = read_evidence(csv_path)
    raw = json.loads(claims_path.read_text(encoding="utf-8-sig"),
                     parse_float=Decimal, object_pairs_hook=unique_object)
    if not isinstance(raw, list) or not raw:
        raise ValueError("claims must be a nonempty JSON array")
    results = []
    seen = set()
    for i, item in enumerate(raw, 1):
        try:
            claim, target, tolerance = normalize(item, conditions)
            if claim["id"] in seen:
                raise ValueError(f"duplicate id: {claim['id']}")
            seen.add(claim["id"])
        except ValueError as error:
            raise ValueError(f"claim {i}: {error}") from None
        results.append(evaluate(claim, target, tolerance, index, conditions))
    counts = {key: sum(r["status"] == key for r in results) for key in STATUSES}
    return {"csv": csv_path.name, "claims": claims_path.name,
            "summary": counts, "results": results}


def describe(c):
    scope = c["group"] + (" vs " + c["baseline"] if "baseline" in c else "")
    scope += "".join(f" | {k}={v}" for k, v in c["where"].items())
    expected = f"{c['op']} {c['value']} {c['unit']}"
    if Decimal(c["tolerance"]):
        expected += " +/- " + c["tolerance"]
    return scope, expected


def text_report(report):
    lines = [f"ClaimCheck | {report['csv']} | {report['claims']}"]
    for r in report["results"]:
        c = r["claim"]
        scope, expected = describe(c)
        actual = f"{r['observed']} {c['unit']}" if r["observed"] else "n/a"
        refs = ", ".join(f"{role}: " + ("/".join(str(m["line"]) for m in matches) or "-")
                         for role, matches in r["evidence"].items())
        lines.append(f"[{r['status']}] {c['id']} {c['metric']} {c['kind']} | {scope}\n"
                     f"  Claim {expected}; observed {actual}; CSV lines {refs}. {r['reason']}")
    lines.append(" | ".join(f"{v} {k}" for k, v in report["summary"].items()))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="experimental summaries")
    parser.add_argument("claims", type=Path, help="JSON array of claims")
    parser.add_argument("--json", type=Path, help="write JSON report; - for JSON stdout")
    parser.add_argument("--html", type=Path, help="write self-contained HTML report")
    args = parser.parse_args(argv)
    stdout_json = args.json == Path("-")
    try:
        paths = [args.csv, args.claims]
        for dest in (args.html, None if stdout_json else args.json):
            if dest is None:
                continue
            if any(dest.resolve() == p.resolve() or
                   (dest.exists() and p.exists() and dest.samefile(p)) for p in paths):
                raise ValueError("report paths must differ from each other and from inputs")
            paths.append(dest)
        report = check(args.csv, args.claims)
        if args.json:
            data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
            if not stdout_json:
                args.json.write_text(data + "\n", encoding="utf-8")
        if args.html:
            args.html.write_text(render_html(report, describe), encoding="utf-8")
        print(data if stdout_json else text_report(report))
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    return int(report["summary"]["supported"] != len(report["results"]))


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
