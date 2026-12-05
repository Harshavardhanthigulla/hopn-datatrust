"""Generate app/sample.csv: deterministic synthetic customer data with planted problems.

All names are invented combinations and all emails use the reserved example.com
domain, so no real personal data is involved. Run: python scripts/make_sample.py
"""

import csv
import random
from pathlib import Path

FIRST = ["Anna", "Lukas", "Sofia", "Jonas", "Clara", "Felix", "Mila", "Noah", "Lea", "Elias",
         "Hannah", "Paul", "Emma", "Leon", "Ida", "Theo", "Marie", "Oskar", "Lina", "Henry"]
LAST = ["Schmidt", "Dubois", "Visser", "Gruber", "Rossi", "Novak", "Larsen", "Keller", "Moreau",
        "Jansen", "Brandt", "Fischer", "Laurent", "Bakker"]
PLACES = [("Germany", "Berlin"), ("Germany", "Hamburg"), ("France", "Paris"), ("France", "Lyon"),
          ("Netherlands", "Amsterdam"), ("Austria", "Vienna")]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
HEADER = ["customer_id", "full_name", "email", "signup_date", "country", "city", "amount"]


def clean_rows(rng: random.Random, count: int) -> list[list[str]]:
    """Valid rows in a mix of supported date formats, so the cleaner has work to do."""
    names = rng.sample([(f, l) for f in FIRST for l in LAST], count)
    rows = []
    for n, (first, last) in enumerate(names, start=1):
        country, city = rng.choice(PLACES)
        y, m, d = rng.choice([2025, 2026]), rng.randint(1, 12), rng.randint(13, 28)
        signup = rng.choice([f"{y}-{m:02d}-{d:02d}", f"{d:02d}.{m:02d}.{y}", f"{d:02d} {MONTHS[m - 1]} {y}"])
        rows.append([f"{n:05d}", f"{first} {last}", f"{first.lower()}.{last.lower()}@example.com",
                     signup, country, city, f"{rng.randint(20, 5000)}.{rng.randint(0, 99):02d}"])
    return rows


def main() -> None:
    rng = random.Random(42)
    rows = clean_rows(rng, 88)

    # Missing values (blank and placeholders).
    rows[3][2] = ""
    rows[10][5] = "N/A"
    rows[22][6] = "null"
    rows[31][3] = " "
    rows[47][4] = ""
    rows[60][2] = "n/a"
    # Invalid values.
    rows[6][2] = rows[6][2].replace("@example.com", "@example")
    rows[14][2] = rows[14][2].replace("@", "")
    rows[28][2] = rows[28][2].replace("@", "@@")
    rows[19][3] = "2026-02-30"
    rows[52][3] = "soon"
    rows[40][6] = "12,50"
    rows[70][6] = "abc"
    # Ambiguous dates: DD/MM or MM/DD cannot be decided.
    rows[8][3] = "03/04/2026"
    rows[36][3] = "07/11/2025"
    rows[75][3] = "02/09/2026"
    # Inconsistent spelling in categorical columns.
    rows[2][5] = rows[2][5].lower()
    rows[12][5] = rows[12][5] + " "
    rows[25][4] = rows[25][4].upper()
    rows[33][4] = " " + rows[33][4]
    rows[44][5] = rows[44][5].upper()
    rows[58][4] = rows[58][4].lower()

    # Near-duplicates: same person entered again with a small typo and a new id.
    for n, src in enumerate([5, 17, 50], start=89):
        r = list(rows[src])
        first, last = r[1].split(" ", 1)
        r[0], r[1] = f"{n:05d}", f"{first} {last[:-1]}"
        rows.append(r)
    # Exact duplicates and one empty row.
    rows += [list(rows[9]), list(rows[27]), list(rows[64]), [""] * len(HEADER)]

    out = Path(__file__).resolve().parent.parent / "app" / "sample.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([HEADER] + rows)
    print(f"Wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main()
