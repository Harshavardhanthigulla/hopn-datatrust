"""Generate app/packs/samples/<pack>.csv: one deterministic synthetic file per domain pack.

All names, IDs and numbers are invented. Emails use the reserved example.com domain and
the patient file contains no names at all, so no real personal data is involved.
Each file has valid rows plus problems planted on purpose; PLANTED lists how many rows
each pack rule should flag, and the tests check exactly that.

Run from the backend folder:  python scripts/make_pack_samples.py
"""

from __future__ import annotations

import csv
import io
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "packs" / "samples"
TODAY = date(2026, 12, 13)  # the "today" the planted ages were designed for; tests use the same date
ROWS = 60

# Rows each pack rule must flag in its sample (anything not listed must flag 0).
PLANTED = {
    "supplier": {"supplier-id-required": 2, "country-code": 2, "de-postcode": 2, "de-vat-id": 2,
                 "de-iban": 1, "bic-format": 2, "review-current": 3},
    "patient": {"case-id-required": 1, "gender-code": 3, "icd10-format": 3, "kvnr-format": 2,
                "discharge-after-admission": 2, "birth-before-admission": 1, "recent-admission": 2},
    "finance": {"transaction-id-required": 1, "currency-code": 2, "amount-range": 2, "credit-debit": 2,
                "de-iban": 2, "cost-centre": 2, "current-period": 3},
    "product": {"gtin-format": 2, "battery-category": 2, "passport-id": 2, "chemistry": 2,
                "capacity-range": 2, "unit-price": 2, "recent-manufacture": 2},
}


def digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def day_between(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def to_csv(header: list[str], rows: list[list[str]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


# --- Supplier master data -------------------------------------------------------------

def supplier() -> str:
    rng = random.Random(101)
    prefixes = ["Nordwind", "Alpenblick", "Rheinauen", "Hansekontor", "Isarwerk", "Elbhafen", "Moselgrund",
                "Taunusfeld", "Spreebogen", "Bodenseer", "Weserland", "Harzquelle"]
    trades = ["Logistik", "Metallbau", "Elektrotechnik", "Verpackung", "Kunststofftechnik"]
    forms = ["GmbH", "AG", "KG"]
    names = [f"{p} {t} {rng.choice(forms)}" for p, t in rng.sample([(p, t) for p in prefixes for t in trades], ROWS)]
    countries = ["DE"] * 6 + ["AT", "FR", "CH", "IT"]

    def postcode(c):
        return digits(rng, 4) if c in ("AT", "CH") else str(rng.randint(10000, 99999))

    def vat(c):
        return {"DE": f"DE{rng.randint(1, 9)}{digits(rng, 8)}", "AT": f"ATU{digits(rng, 8)}",
                "FR": f"FR{digits(rng, 11)}", "CH": f"CHE{digits(rng, 9)}", "IT": f"IT{digits(rng, 11)}"}[c]

    def iban(c):
        return {"DE": f"DE{digits(rng, 20)}", "AT": f"AT{digits(rng, 18)}", "FR": f"FR{digits(rng, 25)}",
                "CH": f"CH{digits(rng, 19)}", "IT": f"IT{digits(rng, 2)}X{digits(rng, 22)}"}[c]

    def bic(c):
        bank = "".join(rng.choice("ABCDEFGHIKLMNOPRSTUVWZ") for _ in range(4))
        return f"{bank}{c}{rng.choice(['FF', 'MM', 'HH', '2X', 'BB'])}" + rng.choice(["", "XXX"])

    rows = []
    for n, name in enumerate(names, start=1):
        c = rng.choice(countries)
        slug = name.split()[0].lower()
        rows.append([f"SUP-{n:04d}", name, c, postcode(c), vat(c), iban(c), bic(c), rng.choice(["14", "30", "45", "60"]),
                     f"orders.{slug}{n}@example.com", day_between(rng, date(2025, 3, 1), date(2026, 11, 30)).isoformat()])
    # Rows used below for base issues, kept apart so every planted count stays exact.
    de = [i for i, r in enumerate(rows) if r[2] == "DE" and i not in (2, 4, 9, 12, 15, 21, 25, 30, 37, 41, 44, 52, 58, 59)]
    # Critical: missing supplier IDs (rejected).
    rows[4][0] = ""
    rows[37][0] = " "
    # Warning: country not an ISO code (these rows are no longer DE, so DE rules skip them).
    rows[9][2], rows[9][3] = "Germany", "10115"
    rows[21][2] = "XX"
    # Critical: German postcode with 4 digits, VAT IDs and IBAN in the wrong format.
    rows[de[2]][3] = "1011"
    rows[de[5]][3] = "8033"
    rows[de[3]][4] = "DE012345678"   # first digit is zero
    rows[de[6]][4] = "DE 123456789"  # contains a space
    rows[de[7]][5] = "DE" + digits(rng, 19)  # 21 characters
    # Warning: BIC with 7 characters and in lower case.
    rows[12][6] = "DEUTDEF"
    rows[30][6] = "deutdeff"
    # Info: records not reviewed for more than two years.
    for i, d in ((15, "2023-06-30"), (41, "2022-11-02"), (52, "2024-01-15")):
        rows[i][9] = d
    # Base issues: a missing email, an exact duplicate and a near-duplicate name.
    rows[25][8] = ""
    rows[58] = list(rows[2])
    rows[59][1] = rows[44][1].replace(" ", "  ", 1)  # same name with a double space: a typical re-keyed record
    header = ["supplier_id", "supplier_name", "country", "postcode", "vat_id", "iban", "bic",
              "payment_terms_days", "contact_email", "last_reviewed"]
    return to_csv(header, rows)


# --- Patient and hospital data (synthetic, no names) ----------------------------------

def patient() -> str:
    rng = random.Random(202)
    wards = ["Cardiology", "Surgery", "Internal medicine", "Neurology", "Orthopaedics"]
    codes = ["I21.0", "J18.9", "K35.8", "S72.0", "E11.9", "I10", "N39.0", "C34.1", "F32.1", "M17.1"]
    rows = []
    for n in range(1, ROWS + 1):
        admission = day_between(rng, date(2026, 1, 5), date(2026, 11, 20))
        birth = day_between(rng, date(1935, 1, 1), date(2004, 12, 31))
        rows.append([f"CASE-2026-{n:05d}", f"{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}{digits(rng, 9)}",
                     rng.choice(["GKV"] * 8 + ["PKV"] * 2), birth.strftime("%d.%m.%Y"),
                     rng.choice(["male", "female", "female", "male", "other", "unknown"]),
                     admission.isoformat(), (admission + timedelta(days=rng.randint(1, 18))).isoformat(),
                     rng.choice(wards), rng.choice(codes)])
    gkv = [i for i, r in enumerate(rows) if r[2] == "GKV"]
    pkv = [i for i, r in enumerate(rows) if r[2] == "PKV"]
    rows[7][0] = ""                                     # Critical: missing case ID
    rows[3][4], rows[19][4], rows[44][4] = "M", "W", "divers"  # Warning: not FHIR codes
    rows[11][8], rows[27][8], rows[50][8] = "I21,0", "i10", "21.0"  # Critical: not ICD-10-GM
    rows[gkv[4]][1] = digits(rng, 9)                    # Critical: GKV number without the letter
    rows[gkv[9]][1] = "A" + digits(rng, 8)              # Critical: too short
    rows[pkv[0]][1] = "B1234"                           # PKV: the GKV-only rule must skip it
    for i in (14, 33):                                  # Critical: discharge before admission
        rows[i][5], rows[i][6] = "2026-06-12", "2026-06-09"
    rows[40][3], rows[40][5], rows[40][6] = "02.03.2026", "2025-11-30", "2025-12-04"  # Warning: born after admission
    for i, (a, d) in ((22, ("2019-04-02", "2019-04-10")), (47, ("2020-09-14", "2020-09-20"))):  # Info: old cases
        rows[i][5], rows[i][6] = a, d
    rows[57] = list(rows[5])                            # Base: exact duplicate
    rows[30][7] = ""                                    # Base: missing ward
    header = ["case_id", "kvnr", "insurance_type", "birth_date", "gender", "admission_date",
              "discharge_date", "ward", "diagnosis_icd10"]
    return to_csv(header, rows)


# --- Financial transactions -----------------------------------------------------------

def finance() -> str:
    rng = random.Random(303)
    parties = ["Nordwind Logistik GmbH", "Alpenblick Verpackung AG", "Rheinauen Metallbau KG", "Hansekontor Elektrotechnik GmbH",
               "Isarwerk Kunststofftechnik GmbH", "Elbhafen Logistik AG", "Moselgrund Metallbau GmbH", "Taunusfeld Verpackung KG"]
    countries = {"Nordwind Logistik GmbH": "DE", "Alpenblick Verpackung AG": "AT", "Rheinauen Metallbau KG": "DE",
                 "Hansekontor Elektrotechnik GmbH": "DE", "Isarwerk Kunststofftechnik GmbH": "DE", "Elbhafen Logistik AG": "DE",
                 "Moselgrund Metallbau GmbH": "FR", "Taunusfeld Verpackung KG": "DE"}
    ibans = {p: (f"DE{digits(rng, 20)}" if c == "DE" else f"{c}{digits(rng, 18 if c == 'AT' else 25)}") for p, c in countries.items()}
    rows = []
    for n in range(1, ROWS + 1):
        party = rng.choice(parties)
        booking = day_between(rng, date(2026, 1, 2), date(2026, 12, 10))
        rows.append([f"TX-2026-{n:06d}", booking.isoformat(), (booking + timedelta(days=rng.choice([0, 0, 1, 2]))).isoformat(),
                     f"{rng.randint(25, 48000)}.{rng.randint(0, 99):02d}", rng.choice(["EUR"] * 9 + ["USD", "CHF"]),
                     rng.choice(["CRDT", "DBIT", "DBIT"]), party, countries[party], ibans[party],
                     rng.choice(["4100", "4200", "4300", "5100", "6100"]), f"Invoice {rng.randint(10000, 99999)}"])
    de = [i for i, r in enumerate(rows) if r[7] == "DE"]
    rows[6][0] = ""                                             # Critical: missing transaction ID
    rows[10][4], rows[34][4] = "EURO", "JPY"                    # Critical: currency not accepted
    rows[13][3], rows[45][3] = "-250.00", "2500000.00"          # Critical: amount out of range
    rows[17][5], rows[38][5] = "CR", "dbit"                     # Critical: not CRDT/DBIT (case-sensitive)
    rows[de[3]][8] = "DE" + digits(rng, 18)                     # Warning: German IBAN too short
    rows[de[8]][8] = "DE89 3704 0044 0532 0130 00"              # Warning: IBAN with spaces
    rows[20][9], rows[49][9] = "410", "41000"                   # Warning: cost centre not 4 digits
    for i, d in ((2, "2025-05-12"), (26, "2025-03-03"), (53, "2025-07-31")):  # Info: closed period
        rows[i][1], rows[i][2] = d, d
    rows[59] = list(rows[11])                                   # Base: exact duplicate
    rows[29][10] = ""                                           # Base: missing reference
    header = ["transaction_id", "booking_date", "value_date", "amount", "currency", "credit_debit",
              "counterparty_name", "counterparty_country", "counterparty_iban", "cost_centre", "reference"]
    return to_csv(header, rows)


# --- Product and battery data ---------------------------------------------------------

def product() -> str:
    rng = random.Random(404)
    lines = [("portable", "Alkaline", 0.003, 1.5, 2.5), ("portable", "NiMH", 0.005, 1.2, 6.0),
             ("LMT", "Li-ion NMC", 0.6, 36, 420.0), ("LMT", "Li-ion LFP", 0.5, 48, 380.0),
             ("EV", "Li-ion NMC", 75.0, 400, 9800.0), ("EV", "Li-ion LFP", 60.0, 350, 7600.0),
             ("industrial", "Li-ion LFP", 10.0, 48, 3900.0), ("SLI", "Lead-acid", 0.84, 12, 140.0)]
    series = ["Volta", "Kestrel", "Polaris", "Orion", "Halden", "Cirrus", "Fjord", "Meridian"]
    models = ["Compact", "Summit", "Harbour", "Lantern", "Granite", "Tundra", "Beacon", "Willow"]
    names = rng.sample([f"{s} {m}" for s in series for m in models], ROWS)
    rows = []
    for n in range(1, ROWS + 1):
        category, chemistry, kwh, volts, price = rng.choice(lines)
        rows.append([f"BAT-{n:05d}", f"{names[n - 1]} {category}", f"40{digits(rng, 11)}",
                     category, chemistry, f"{kwh * rng.uniform(0.9, 1.1):.3f}", f"{volts}",
                     day_between(rng, date(2023, 6, 1), date(2026, 11, 30)).isoformat(),
                     f"BP-{digits(rng, 4)}-{digits(rng, 6)}", f"{price * rng.uniform(0.9, 1.15):.2f}"])
    by_cat = {c: [i for i, r in enumerate(rows) if r[3] == c] for c in ("EV", "LMT", "portable")}
    rows[5][2], rows[41][2] = "40" + digits(rng, 9), "40" + digits(rng, 13)  # Critical: GTIN of 11 and 15 digits
    rows[9][3], rows[52][3] = "e-bike", "automotive"                        # Critical: not a regulation category
    rows[by_cat["EV"][1]][8] = ""                                           # Critical: passport ID missing
    rows[by_cat["LMT"][2]][8] = ""
    rows[by_cat["portable"][0]][8] = ""                                     # portable: not required, so not flagged
    rows[16][4], rows[47][4] = "Li-Ion", "Lithium"                          # Warning: unknown chemistry
    rows[23][5], rows[36][5] = "75000", "0"                                 # Warning: Wh entered as kWh, and zero
    rows[28][9], rows[44][9] = "0", "985000"                                # Warning: price out of range
    for i, d in ((12, "2019-02-11"), (33, "2020-08-25")):                   # Info: older stock
        rows[i][7] = d
    rows[58] = list(rows[3])                                                # Base: exact duplicate
    rows[59][1] = rows[20][1].replace("o", "0", 1)  # Base: near-duplicate name (a zero typed for an "o")
    header = ["product_id", "product_name", "gtin", "battery_category", "chemistry", "rated_capacity_kwh",
              "nominal_voltage_v", "manufacturing_date", "battery_passport_id", "unit_price_eur"]
    return to_csv(header, rows)


BUILDERS = {"supplier": supplier, "patient": patient, "finance": finance, "product": product}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for pack_id, build in BUILDERS.items():
        (OUT / f"{pack_id}.csv").write_text(build(), encoding="utf-8", newline="")
        print(f"wrote {OUT / f'{pack_id}.csv'}")


if __name__ == "__main__":
    main()
