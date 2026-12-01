"""Add extended tables to flights.db: fares (DB1B) and airline_finance (DOT quarterly review).

Run after build_db.py: python3 extend_db.py
Sources:
  fares           data/raw/extra/DB1BMarket_2025_<q>.zip  (BTS DB1B Market, 10% ticket sample)
  airline_finance https://datahub.transportation.gov/resource/6mpe-e53g.json (Airline Quarterly Financial Review)
"""
import csv, glob, io, json, os, sqlite3, urllib.parse, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "flights.db")
EXTRA = os.path.join(HERE, "data", "raw", "extra")
YEAR = 2025
# DOT airline id (from BTS DOT_ID_Reporting_Airline) -> carrier code, for the 14 carriers in `airlines`.
DOT_ID = {"19805": "AA", "19930": "AS", "20409": "B6", "19790": "DL", "20452": "YX", "20397": "OH",
          "20304": "OO", "19977": "UA", "20416": "NK", "19393": "WN", "20436": "F9", "20368": "G4",
          "19690": "HA", "20398": "MQ"}
FIN_ITEMS = {1: "operating_revenue", 2: "operating_expenses", 3: "operating_profit", 4: "net_income",
             5: "revenue_passenger_miles", 6: "available_seat_miles", 24: "employees", 3000: "total_debt"}


def load_fares(con, carriers):
    """Aggregate raw DB1B tickets to quarter x carrier x origin x dest. Cleaning: no bulk fares, fare $20-$5000."""
    agg = {}  # key -> [sum_fare_x_pax, pax, sum_dist_x_pax]
    raw_rows = kept = 0
    for z in sorted(glob.glob(os.path.join(EXTRA, f"DB1BMarket_{YEAR}_*.zip"))):
        with zipfile.ZipFile(z) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".csv"))
            with zf.open(name) as f:
                for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    raw_rows += 1
                    c = r["TkCarrier"]
                    if c not in carriers or r["BulkFare"] != "0.00":
                        continue
                    try:
                        fare, pax, dist = float(r["MktFare"]), float(r["Passengers"]), float(r["MktDistance"])
                    except ValueError:
                        continue
                    if not 20 <= fare <= 5000:
                        continue
                    kept += 1
                    k = (int(r["Quarter"]), c, r["Origin"], r["Dest"])
                    a = agg.setdefault(k, [0.0, 0.0, 0.0])
                    a[0] += fare * pax; a[1] += pax; a[2] += dist * pax
        print("read", os.path.basename(z), flush=True)
    con.execute("""CREATE TABLE fares (quarter INTEGER, carrier TEXT, origin TEXT, dest TEXT,
        avg_fare REAL, sample_passengers INTEGER, avg_distance REAL)""")
    con.executemany("INSERT INTO fares VALUES (?,?,?,?,?,?,?)",
                    [(q, c, o, d, round(a[0] / a[1], 2), int(a[1]), round(a[2] / a[1], 1))
                     for (q, c, o, d), a in agg.items() if a[1] > 0])
    con.execute("CREATE INDEX idx_fares_route ON fares(origin, dest)")
    con.execute("CREATE INDEX idx_fares_carrier ON fares(carrier)")
    print(f"fares: {raw_rows} raw rows, {kept} kept, {len(agg)} aggregated rows")


def load_finance(con):
    url = "https://datahub.transportation.gov/resource/6mpe-e53g.json?" + urllib.parse.urlencode({
        "$where": f"year={YEAR} AND period_type='Q' AND group_name='Pax Carrier Detail' AND item_id in({','.join(map(str, FIN_ITEMS))})",
        "$limit": 50000})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    rows = json.load(urllib.request.urlopen(req, timeout=120))
    data = {}
    for r in rows:
        carrier = DOT_ID.get(r["airlineid"])
        if carrier:
            data.setdefault((carrier, int(r["quarter"])), {})[FIN_ITEMS[int(r["item_id"])]] = float(r["val"])
    cols = list(FIN_ITEMS.values())
    con.execute(f"CREATE TABLE airline_finance (carrier TEXT, quarter INTEGER, {', '.join(c + ' REAL' for c in cols)}, "
                "load_factor REAL)")
    out = []
    for (c, q), d in sorted(data.items()):
        lf = round(d["revenue_passenger_miles"] / d["available_seat_miles"], 4) if d.get("available_seat_miles") else None
        out.append((c, q, *[d.get(k) for k in cols], lf))
    con.executemany(f"INSERT INTO airline_finance VALUES (?,?,{','.join('?' * len(cols))},?)", out)
    print("airline_finance rows:", len(out), "quarters:", sorted({q for _, q in data}))


def read_zip_csv(path):
    """Yield dict rows from the single CSV inside a zip."""
    with zipfile.ZipFile(path) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".csv"))
        with zf.open(name) as f:
            yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_route_traffic(con, carriers):
    """BTS T-100 domestic segment (US carriers): monthly traffic per carrier and route. Scheduled passenger service only."""
    con.execute("""CREATE TABLE route_traffic (year INTEGER, month INTEGER, carrier TEXT, origin TEXT, dest TEXT,
        departures_scheduled INTEGER, departures_performed INTEGER, seats INTEGER, passengers INTEGER,
        freight_lbs REAL, distance REAL, air_time_minutes REAL)""")
    # T-100 has one row per aircraft type. Merge to one row per carrier, route and month (easier for a small model).
    agg = {}
    for r in read_zip_csv(os.path.join(EXTRA, "T100_segment_2025.zip")):
        if r["UNIQUE_CARRIER"] not in carriers or r["CLASS"] != "F" or float(r["DEPARTURES_PERFORMED"]) <= 0:
            continue
        k = (int(r["YEAR"]), int(r["MONTH"]), r["UNIQUE_CARRIER"], r["ORIGIN"], r["DEST"])
        a = agg.setdefault(k, [0, 0, 0, 0, 0.0, 0.0, 0.0])
        a[0] += int(float(r["DEPARTURES_SCHEDULED"])); a[1] += int(float(r["DEPARTURES_PERFORMED"]))
        a[2] += int(float(r["SEATS"])); a[3] += int(float(r["PASSENGERS"]))
        a[4] += fnum(r["FREIGHT"]) or 0.0; a[5] = fnum(r["DISTANCE"]) or a[5]; a[6] += fnum(r["AIR_TIME"]) or 0.0
    rows = [(*k, *v) for k, v in agg.items()]
    con.executemany("INSERT INTO route_traffic VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.execute("CREATE INDEX idx_rt_route ON route_traffic(origin, dest)")
    print("route_traffic rows:", len(rows))


def load_baggage(con, carriers):
    """BTS mishandled baggage and wheelchairs/scooters, by carrier and month. FORM-1 and FORM-2 are two report types."""
    con.execute("""CREATE TABLE baggage (year INTEGER, month INTEGER, carrier TEXT, form_type TEXT,
        mishandled_baggage INTEGER, enplaned_baggage INTEGER, mishandled_wheelchairs_scooters INTEGER,
        enplaned_wheelchairs_scooters INTEGER)""")
    rows = [(int(r["YEAR"]), int(r["MONTH"]), r["CARRIER"], r["FORM_TYPE"], int(float(r["MISHANDLED_BAGGAGE"])),
             int(float(r["ENPLANED_BAGGAGE"])), int(float(r["MISHANDLED_WCHR_SCTR"])), int(float(r["ENPLANED_WCHR_SCTR"])))
            for r in read_zip_csv(os.path.join(EXTRA, "baggage_2025.zip")) if r["CARRIER"] in carriers]
    con.executemany("INSERT INTO baggage VALUES (?,?,?,?,?,?,?,?)", rows)
    print("baggage rows:", len(rows))


def load_fuel(con, carriers):
    """Form 41 Schedule P-12(a): monthly fuel gallons and cost per carrier (scheduled + nonscheduled, total)."""
    con.execute("""CREATE TABLE airline_fuel (year INTEGER, month INTEGER, carrier TEXT, total_gallons REAL,
        total_cost REAL, domestic_gallons REAL, domestic_cost REAL, international_gallons REAL,
        international_cost REAL, cost_per_gallon REAL)""")
    rows = []
    for r in read_zip_csv(os.path.join(EXTRA, "fuel_p12a_2025.zip")):
        if r["UNIQUE_CARRIER"] not in carriers:
            continue
        g, c = fnum(r["TOTAL_GALLONS"]), fnum(r["TOTAL_COST"])
        rows.append((int(r["YEAR"]), int(r["MONTH"]), r["UNIQUE_CARRIER"], g, c, fnum(r["TDOMT_GALLONS"]),
                     fnum(r["TDOMT_COST"]), fnum(r["TINT_GALLONS"]), fnum(r["TINT_COST"]),
                     round(c / g, 3) if g and c is not None else None))
    con.executemany("INSERT INTO airline_fuel VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    print("airline_fuel rows:", len(rows))


def load_holidays(con):
    """US federal holidays in 2025 (hand-written, no download)."""
    con.execute("CREATE TABLE holidays (holiday_date TEXT PRIMARY KEY, holiday_name TEXT)")
    con.executemany("INSERT INTO holidays VALUES (?,?)", [
        ("2025-01-01", "New Year's Day"), ("2025-01-20", "Martin Luther King Jr. Day"),
        ("2025-02-17", "Presidents' Day"), ("2025-05-26", "Memorial Day"), ("2025-06-19", "Juneteenth"),
        ("2025-07-04", "Independence Day"), ("2025-09-01", "Labor Day"), ("2025-10-13", "Columbus Day"),
        ("2025-11-11", "Veterans Day"), ("2025-11-27", "Thanksgiving Day"), ("2025-12-25", "Christmas Day")])
    print("holidays rows: 11")


def load_complaints(con, carriers):
    """DOT Air Travel Consumer Report, Table 2 (via parse_complaints.py): consumer submissions per airline per month, Jan to Jul 2025."""
    con.execute("CREATE TABLE complaints (year INTEGER, month INTEGER, carrier TEXT, submissions INTEGER)")
    with open(os.path.join(EXTRA, "complaints.csv"), encoding="utf-8") as f:
        rows = [(int(r["year"]), int(r["month"]), r["carrier"], int(r["submissions"]))
                for r in csv.DictReader(f) if r["carrier"] in carriers]
    con.executemany("INSERT INTO complaints VALUES (?,?,?,?)", rows)
    print("complaints rows:", len(rows))


def main():
    con = sqlite3.connect(DB)
    for t in ("fares", "airline_finance", "route_traffic", "baggage", "airline_fuel", "holidays", "complaints"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    carriers = {r[0] for r in con.execute("SELECT carrier FROM airlines")}
    load_fares(con, carriers)
    load_finance(con)
    load_route_traffic(con, carriers)
    load_baggage(con, carriers)
    load_fuel(con, carriers)
    load_holidays(con)
    load_complaints(con, carriers)
    con.commit()
    con.close()


if __name__ == "__main__":
    main()
