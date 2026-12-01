"""Build flights.db (SQLite) from raw downloads in data/raw.

Core tables: flights, airports, aircraft, aircraft_models, airlines,
cancellation_codes. Run: python3 build_db.py
"""
import csv, io, sqlite3, zipfile, glob, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
DB = os.path.join(HERE, "data", "flights.db")
YEAR = 2025  # BTS year to load

# BTS column -> (our column, SQL type)
FLIGHT_COLS = [
    ("FlightDate", "flight_date", "TEXT"), ("Year", "year", "INTEGER"),
    ("Month", "month", "INTEGER"), ("DayofMonth", "day_of_month", "INTEGER"),
    ("DayOfWeek", "day_of_week", "INTEGER"),
    ("Reporting_Airline", "carrier", "TEXT"), ("Tail_Number", "tail_number", "TEXT"),
    ("Flight_Number_Reporting_Airline", "flight_number", "TEXT"),
    ("Origin", "origin", "TEXT"), ("OriginCityName", "origin_city", "TEXT"),
    ("OriginState", "origin_state", "TEXT"),
    ("Dest", "dest", "TEXT"), ("DestCityName", "dest_city", "TEXT"),
    ("DestState", "dest_state", "TEXT"),
    ("CRSDepTime", "sched_dep_time", "TEXT"), ("DepTime", "dep_time", "TEXT"),
    ("DepDelay", "dep_delay", "REAL"), ("TaxiOut", "taxi_out", "REAL"),
    ("TaxiIn", "taxi_in", "REAL"), ("CRSArrTime", "sched_arr_time", "TEXT"),
    ("ArrTime", "arr_time", "TEXT"), ("ArrDelay", "arr_delay", "REAL"),
    ("Cancelled", "cancelled", "INTEGER"), ("CancellationCode", "cancellation_code", "TEXT"),
    ("Diverted", "diverted", "INTEGER"), ("AirTime", "air_time", "REAL"),
    ("Distance", "distance", "REAL"),
    ("CarrierDelay", "carrier_delay", "REAL"), ("WeatherDelay", "weather_delay", "REAL"),
    ("NASDelay", "nas_delay", "REAL"), ("SecurityDelay", "security_delay", "REAL"),
    ("LateAircraftDelay", "late_aircraft_delay", "REAL"),
]

AIRLINES = [  # BTS Reporting_Airline code -> name (carriers seen in the data; check after each rebuild)
    ("AA", "American Airlines"), ("AS", "Alaska Airlines"),
    ("B6", "JetBlue Airways"), ("DL", "Delta Air Lines"), ("F9", "Frontier Airlines"),
    ("G4", "Allegiant Air"), ("HA", "Hawaiian Airlines"), ("MQ", "Envoy Air"),
    ("NK", "Spirit Airlines"), ("OH", "PSA Airlines"), ("OO", "SkyWest Airlines"),
    ("UA", "United Air Lines"), ("WN", "Southwest Airlines"), ("YX", "Republic Airline"),
]
CANCEL = [("A", "Carrier"), ("B", "Weather"), ("C", "National Air System"), ("D", "Security")]


def num(v, typ):
    if v == "" or v is None:
        return None
    try:
        return int(float(v)) if typ == "INTEGER" else (float(v) if typ == "REAL" else v)
    except ValueError:
        return None


def load_flights(con):
    cols = ", ".join(f"{c} {t}" for _, c, t in FLIGHT_COLS)
    con.execute(f"CREATE TABLE flights (flight_id INTEGER PRIMARY KEY, {cols})")
    ins = f"INSERT INTO flights ({', '.join(c for _, c, _ in FLIGHT_COLS)}) VALUES ({', '.join('?' * len(FLIGHT_COLS))})"
    for z in sorted(glob.glob(os.path.join(RAW, f"bts_{YEAR}_*.zip"))):
        with zipfile.ZipFile(z) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".csv"))
            with zf.open(name) as f:
                rd = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
                batch = []
                for r in rd:
                    batch.append([num(r[b], t) for b, _, t in FLIGHT_COLS])
                    if len(batch) >= 50000:
                        con.executemany(ins, batch); batch = []
                if batch:
                    con.executemany(ins, batch)
        con.commit()
        print("loaded", os.path.basename(z), flush=True)


def load_airports(con):
    con.execute("""CREATE TABLE airports (iata_code TEXT PRIMARY KEY, name TEXT, type TEXT,
        city TEXT, state TEXT, country TEXT, latitude REAL, longitude REAL, elevation_ft INTEGER)""")
    with open(os.path.join(RAW, "airports.csv"), encoding="utf-8") as f:
        rows = []
        for r in csv.DictReader(f):
            if r["iata_code"] and r["type"] in ("large_airport", "medium_airport", "small_airport") \
                    and r["scheduled_service"] == "yes":
                rows.append((r["iata_code"], r["name"], r["type"], r["municipality"],
                             r["iso_region"].split("-")[-1], r["iso_country"],
                             num(r["latitude_deg"], "REAL"), num(r["longitude_deg"], "REAL"),
                             num(r["elevation_ft"], "INTEGER")))
    con.executemany("INSERT OR IGNORE INTO airports VALUES (?,?,?,?,?,?,?,?,?)", rows)


def load_faa(con):
    con.execute("""CREATE TABLE aircraft_models (model_code TEXT PRIMARY KEY, manufacturer TEXT,
        model TEXT, aircraft_type TEXT, engine_type TEXT, num_engines INTEGER, num_seats INTEGER,
        weight_class TEXT)""")
    con.execute("""CREATE TABLE aircraft (tail_number TEXT PRIMARY KEY, model_code TEXT,
        year_manufactured INTEGER, registrant_name TEXT, registrant_state TEXT,
        FOREIGN KEY (model_code) REFERENCES aircraft_models(model_code))""")
    faa = os.path.join(RAW, "faa")
    with open(os.path.join(faa, "ACFTREF.txt"), encoding="utf-8-sig", errors="replace") as f:
        rows = [(r["CODE"].strip(), r["MFR"].strip(), r["MODEL"].strip(), r["TYPE-ACFT"].strip(),
                 r["TYPE-ENG"].strip(), num(r["NO-ENG"].strip(), "INTEGER"),
                 num(r["NO-SEATS"].strip(), "INTEGER"), r["AC-WEIGHT"].strip())
                for r in csv.DictReader(f)]
    con.executemany("INSERT OR IGNORE INTO aircraft_models VALUES (?,?,?,?,?,?,?,?)", rows)
    with open(os.path.join(faa, "MASTER.txt"), encoding="utf-8-sig", errors="replace") as f:
        rows = [("N" + r["N-NUMBER"].strip(), r["MFR MDL CODE"].strip(),
                 num(r["YEAR MFR"].strip(), "INTEGER"), r["NAME"].strip(), r["STATE"].strip())
                for r in csv.DictReader(f)]
    # FAA N-numbers have no "N"; BTS tail numbers have it. We add it here so a plain JOIN works.
    con.executemany("INSERT OR IGNORE INTO aircraft VALUES (?,?,?,?,?)", rows)


def main():
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    con.execute("PRAGMA journal_mode=OFF"); con.execute("PRAGMA synchronous=OFF")
    load_flights(con)
    load_airports(con)
    load_faa(con)
    con.execute("CREATE TABLE airlines (carrier TEXT PRIMARY KEY, airline_name TEXT)")
    con.executemany("INSERT INTO airlines VALUES (?,?)", AIRLINES)
    con.execute("CREATE TABLE cancellation_codes (code TEXT PRIMARY KEY, reason TEXT)")
    con.executemany("INSERT INTO cancellation_codes VALUES (?,?)", CANCEL)
    for c in ("carrier", "origin", "dest", "tail_number", "flight_date", "month"):
        con.execute(f"CREATE INDEX idx_flights_{c} ON flights({c})")
    con.commit()
    for t in ("flights", "airports", "aircraft", "aircraft_models", "airlines"):
        print(t, con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    print("carriers in flights not in airlines:", con.execute(
        "SELECT DISTINCT carrier FROM flights WHERE carrier NOT IN (SELECT carrier FROM airlines)").fetchall())
    con.close()


if __name__ == "__main__":
    main()
