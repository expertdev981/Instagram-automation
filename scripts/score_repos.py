"""Compute weighted repository scores from docs/research/repo_scores.csv.

Weights (from the project brief): production quality 25%, automation 20%,
integration 20%, maintenance 15%, cost efficiency 10%, licence suitability 10%.
Usage: python scripts/score_repos.py [--ops] > docs/research/scored_table.md
"""
import csv
import sys
from pathlib import Path

WEIGHTS = {"pq": 0.25, "au": 0.20, "in": 0.20, "ma": 0.15, "ce": 0.10, "li": 0.10}


def score(row: dict) -> float:
    return round(sum(float(row[k]) * w for k, w in WEIGHTS.items()), 2)


def main() -> None:
    path = Path(__file__).resolve().parent.parent / "docs/research/repo_scores.csv"
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        r["score"] = score(r)
    rows.sort(key=lambda r: (r["category"], -r["score"]))
    out = sys.stdout
    if "--ops" in sys.argv:
        out.write("| Repository | Language | GPU / hardware | Local execution | Paid service | Pipeline notes / risks |\n")
        out.write("|---|---|---|---|---|---|\n")
        for r in rows:
            out.write(f"| {r['repo']} | {r['lang']} | {r['gpu']} | {r['local']} | {r['paid']} | {r['notes']} |\n")
        return
    out.write("| Category | Repository | Stars | Last push | Licence | PQ | AU | IN | MA | CE | LI | **Score /10** | Decision |\n")
    out.write("|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|\n")
    for r in rows:
        stars = f"{int(r['stars']):,}" if r["stars"] != "0" else "n/a"
        out.write(
            f"| {r['category']} | {r['repo']} | {stars} | {r['last_push']} | {r['license']} | "
            f"{r['pq']} | {r['au']} | {r['in']} | {r['ma']} | {r['ce']} | {r['li']} | **{r['score']}** | {r['decision']} |\n"
        )


if __name__ == "__main__":
    main()
