"""Digit-level confusions from paired substitutions in data/results/errors.csv.

For each same-length substitution (e.g. 2010 -> 2070) count which digit became which.
Writes data/results/digit_confusions.csv (engine, variant, expected_digit, got_digit, count)
and prints the "1 -> 7" count per variant, the error behind 2010 -> 2070.
"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

from common import load_config

RESULTS = Path(load_config()["paths"]["data_dir"]) / "results"


def main():
    conf = defaultdict(Counter)
    with open(RESULTS / "errors.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["field"] != "number" or r["error"] != "substituted":
                continue
            exp, got = r["expected"], r["got"]
            if len(exp) != len(got):
                continue
            for a, b in zip(exp, got):
                if a != b and a.isdigit() and b.isdigit():
                    conf[(r["engine"], r["variant"])][(a, b)] += 1
    rows = [{"engine": e, "variant": v, "expected_digit": a, "got_digit": b, "count": n}
            for (e, v), c in sorted(conf.items()) for (a, b), n in c.most_common()]
    with open(RESULTS / "digit_confusions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["engine", "variant", "expected_digit", "got_digit", "count"])
        w.writeheader()
        w.writerows(rows)
    for (e, v), c in sorted(conf.items()):
        print(f"{e:9} {v:20} 1->7: {c[('1', '7')]:3}  total digit swaps: {sum(c.values()):3}  top: {c.most_common(4)}")


if __name__ == "__main__":
    main()
