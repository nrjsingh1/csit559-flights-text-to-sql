"""Parse DOT Air Travel Consumer Report PDFs (Table 2: submissions regarding U.S. airlines) to a CSV.

Needs PyMuPDF:  uv run --no-project --with pymupdf python parse_complaints.py
Input : data/raw/extra/complaints/*.pdf   Output: data/raw/extra/complaints.csv
Notes : "submissions" = complaints + inquiries + opinions (DOT format since June 2023).
        DOT had not released Aug to Dec 2025 data (new complaint system), so the CSV covers Jan to Jul 2025.
        Report files are named by RELEASE month; the data month is read from the table header.
"""
import csv, glob, os, re
import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "data", "raw", "extra", "complaints")
OUT = os.path.join(HERE, "data", "raw", "extra", "complaints.csv")
MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
          "OCTOBER", "NOVEMBER", "DECEMBER"]
# ATCR airline name -> BTS carrier code (only airlines that exist in our `airlines` table)
CARRIER = {"ALASKA AIRLINES": "AS", "ALLEGIANT AIR": "G4", "AMERICAN AIRLINES": "AA", "DELTA AIR LINES": "DL",
           "FRONTIER AIRLINES": "F9", "HAWAIIAN AIRLINES": "HA", "JETBLUE AIRWAYS": "B6",
           "SOUTHWEST AIRLINES": "WN", "SPIRIT AIRLINES": "NK", "UNITED AIRLINES": "UA",
           "SKYWEST AIRLINES": "OO", "ENVOY AIR": "MQ", "PSA AIRLINES": "OH", "REPUBLIC AIRLINES": "YX"}


def main():
    rows, seen = [], {}
    for f in sorted(glob.glob(os.path.join(SRC, "*.pdf"))):
        text = "\n".join(p.get_text() for p in pymupdf.open(f))
        m = re.search(r"\nU\.S\. AIRLINES1?\s*\n([A-Z]+) (20\d\d)\s*\n(.*?)\nTOTAL\s*\n\s*([\d,]+)", text, re.S)
        if not m:
            print("no Table 2:", os.path.basename(f)); continue
        month, year = MONTHS.index(m.group(1)) + 1, int(m.group(2))
        body = [x.strip() for x in m.group(3).split("\n") if x.strip()]
        pairs = [(body[i].upper(), int(body[i + 1].replace(",", ""))) for i in range(0, len(body) - 1, 2)]
        total = int(m.group(4).replace(",", ""))
        assert sum(n for _, n in pairs) == total, f"sum mismatch in {f}"
        if (year, month) in seen:
            print("duplicate month, keeping the later file:", year, month)
        seen[(year, month)] = [(year, month, CARRIER.get(a), a.title(), n) for a, n in pairs]
        print(f"{year}-{month:02d} {os.path.basename(f)[:45]:45} airlines={len(pairs)} total={total:,} (sum OK)")
    for k in sorted(seen):
        rows += seen[k]
    with open(OUT, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["year", "month", "carrier", "airline_name", "submissions"]); w.writerows(rows)
    print("wrote", len(rows), "rows,", sum(1 for r in rows if r[2]), "with a carrier code in our airlines table")


if __name__ == "__main__":
    main()
