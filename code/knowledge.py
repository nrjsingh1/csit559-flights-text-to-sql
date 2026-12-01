"""Knowledge for adaptation: column notes (for RAG) and example question-SQL pairs.

IMPORTANT: none of these questions may appear in eval_questions.json (no leak).
Add notes and examples for new tables here when they are loaded.
"""

DOCS = [
    "flights: one row per flight in 2025. flight_date is text 'YYYY-MM-DD'. year, month (1-12), day_of_month, day_of_week (1=Monday, 7=Sunday).",
    "flights.carrier is the 2-letter airline code (e.g. 'DL', 'AA', 'UA', 'WN'). To get the airline name, JOIN airlines ON flights.carrier = airlines.carrier and use airlines.airline_name.",
    "flights.origin and flights.dest are 3-letter IATA airport codes (e.g. 'JFK', 'LAX', 'ORD'). origin_city and dest_city look like 'New York, NY'. origin_state and dest_state are 2-letter states. For airport details JOIN airports ON flights.origin = airports.iata_code.",
    "flights.dep_delay and arr_delay are in minutes. Negative means early. They are NULL for cancelled flights. 'Delayed' usually means arr_delay > 15 (or dep_delay > 15). Always filter cancelled = 0 when averaging delays.",
    "flights.cancelled and diverted are 0 or 1. cancellation_code is 'A' carrier, 'B' weather, 'C' national air system, 'D' security. JOIN cancellation_codes ON flights.cancellation_code = cancellation_codes.code to get the reason text.",
    "flights.carrier_delay, weather_delay, nas_delay, security_delay, late_aircraft_delay are minutes of delay by cause. They are filled only for flights with arr_delay >= 15, else NULL.",
    "flights.distance is in miles. air_time, taxi_out, taxi_in are minutes. sched_dep_time, dep_time, sched_arr_time, arr_time are text 'HHMM' (e.g. '0856').",
    "flights.tail_number is the aircraft registration like 'N485PX' (7% of flights have none). JOIN aircraft ON flights.tail_number = aircraft.tail_number.",
    "aircraft: one row per registered US aircraft. tail_number, model_code, year_manufactured (aircraft age = 2025 - year_manufactured), registrant_name, registrant_state. model_code is a numeric FAA code, NOT a manufacturer name.",
    "aircraft_models: JOIN aircraft ON aircraft.model_code = aircraft_models.model_code. Columns manufacturer (UPPERCASE, e.g. 'BOEING', 'AIRBUS', 'AIRBUS INDUSTRIE', 'EMBRAER S A', 'BOMBARDIER INC'), model (e.g. '737-800', 'A320-232'), num_seats (certified maximum seating from the FAA, NOT the airline's real seat count, often wrong), num_engines, weight_class. Airbus appears as both 'AIRBUS' and 'AIRBUS INDUSTRIE'; use LIKE 'AIRBUS%'.",
    "airports: only airports with scheduled service. iata_code, name, city, state, country, latitude, longitude, elevation_ft. Some small origins in flights are missing here, so use a LEFT JOIN if you must keep all flights. airports.name is the full airport name (e.g. 'John F. Kennedy International Airport'), NOT a code. To filter by a code like 'JFK' use flights.origin / flights.dest or airports.iata_code; for flight counts you usually do not need the airports table at all.",
    "airlines: 14 carriers. carrier (code) and airline_name (e.g. 'Delta Air Lines', 'Southwest Airlines'). Names are not in the flights table.",
    "A route is an origin and dest pair. Group by origin, dest to count or average per route. Busiest means the largest COUNT(*).",
    "route_traffic: monthly traffic from BTS T-100. One row per carrier, origin, dest and month (year 2025), scheduled passenger service only. Columns departures_scheduled, departures_performed, seats, passengers (people actually carried), freight_lbs, distance (miles), air_time_minutes. Load factor = passengers / seats. To total over routes or months, use SUM. JOIN airlines ON route_traffic.carrier = airlines.carrier for the airline name.",
    "fares: average ticket prices from DOT DB1B, only quarter 1 and 2 of 2025. One row per quarter, carrier, origin, dest. avg_fare is in dollars. sample_passengers is a 10% ticket sample, not the real passenger count. For an overall average fare weight by passengers: SUM(avg_fare * sample_passengers) / SUM(sample_passengers). Regional airlines (OO, MQ, OH, YX) have no fares.",
    "airline_finance: quarterly money figures per airline, year 2025, quarter 1 to 4. operating_revenue, operating_expenses, operating_profit, net_income and total_debt are in US dollars (not millions). For a yearly total, SUM over the quarters (employees and total_debt are levels, so do not sum them). revenue_passenger_miles, available_seat_miles, load_factor, employees. JOIN airlines ON airline_finance.carrier = airlines.carrier. The table has NO year column (every row is 2025) and carrier holds the 2-letter code ('UA'), not the airline name. Filter with carrier = 'UA' or JOIN airlines to match a name.",
    "baggage: monthly mishandled baggage per airline in 2025. mishandled_baggage and enplaned_baggage (all checked bags), plus wheelchairs and scooters. Rate = mishandled_baggage / enplaned_baggage. IMPORTANT: Delta, American, Alaska and United have TWO rows per month (form_type FORM-1 and FORM-2) that must be added together (SUM) to get the airline total. Other airlines have one row per month.",
    "airline_fuel: monthly fuel use per airline in 2025. total_gallons, total_cost (dollars), domestic and international parts, cost_per_gallon. Use SUM(total_cost) / SUM(total_gallons) for a yearly price per gallon. Regional airlines (OH, MQ, YX, OO) show almost no fuel because their main airline partner pays for it.",
    "holidays: 11 US federal holidays in 2025. holiday_date is text 'YYYY-MM-DD' and holiday_name (e.g. 'Thanksgiving Day', 'Christmas Day'). JOIN flights ON flights.flight_date = holidays.holiday_date.",
    "complaints: consumer submissions to the DOT (complaints, inquiries and opinions together) per airline per month. ONLY January to July 2025 (month 1 to 7) and only 10 airlines (AA, AS, B6, DL, F9, G4, HA, NK, UA, WN). Columns year, month, carrier, submissions. JOIN airlines ON complaints.carrier = airlines.carrier. Complaints are recorded per airline only: there is NO airport, route or aircraft information, so a question like 'which airport has the most complaints' cannot be answered. Say that, then offer the per-airline result.",
]

EXAMPLES = [
    ("How many flights were cancelled in March 2025?",
     "SELECT COUNT(*) FROM flights WHERE cancelled = 1 AND month = 3"),
    ("What is the average departure delay of Delta flights?",
     "SELECT ROUND(AVG(f.dep_delay),2) FROM flights f JOIN airlines a ON f.carrier = a.carrier WHERE a.airline_name = 'Delta Air Lines' AND f.cancelled = 0"),
    ("Which 5 airports had the most departures?",
     "SELECT origin, COUNT(*) AS n FROM flights GROUP BY origin ORDER BY n DESC LIMIT 5"),
    ("What share of United flights arrived more than 15 minutes late?",
     "SELECT ROUND(100.0 * SUM(f.arr_delay > 15) / COUNT(*), 2) FROM flights f JOIN airlines a ON f.carrier = a.carrier WHERE a.airline_name = 'United Air Lines' AND f.cancelled = 0"),
    ("How many flights were operated by Boeing aircraft?",
     "SELECT COUNT(*) FROM flights f JOIN aircraft a ON f.tail_number = a.tail_number JOIN aircraft_models m ON a.model_code = m.model_code WHERE m.manufacturer = 'BOEING'"),
    ("What is the average age of the aircraft flown by Alaska Airlines?",
     "SELECT ROUND(AVG(2025 - a.year_manufactured),1) FROM flights f JOIN airlines al ON f.carrier = al.carrier JOIN aircraft a ON f.tail_number = a.tail_number WHERE al.airline_name = 'Alaska Airlines' AND a.year_manufactured > 0"),
    ("Which month had the most weather cancellations?",
     "SELECT month, COUNT(*) AS n FROM flights WHERE cancellation_code = 'B' GROUP BY month ORDER BY n DESC LIMIT 1"),
    ("What are the 3 busiest routes between two cities by number of flights?",
     "SELECT origin, dest, COUNT(*) AS n FROM flights GROUP BY origin, dest ORDER BY n DESC LIMIT 3"),
    ("What is the longest flight distance in the data and between which airports?",
     "SELECT origin, dest, MAX(distance) FROM flights"),
    ("How many flights left from airports in Texas on weekends?",
     "SELECT COUNT(*) FROM flights WHERE origin_state = 'TX' AND day_of_week IN (6,7)"),
    ("What is the name of the airport with code SEA and how high is it?",
     "SELECT name, elevation_ft FROM airports WHERE iata_code = 'SEA'"),
    ("Which airline has the most Embraer aircraft flights?",
     "SELECT al.airline_name, COUNT(*) AS n FROM flights f JOIN airlines al ON f.carrier = al.carrier JOIN aircraft a ON f.tail_number = a.tail_number JOIN aircraft_models m ON a.model_code = m.model_code WHERE m.manufacturer LIKE 'EMBRAER%' GROUP BY al.airline_name ORDER BY n DESC LIMIT 1"),
    ("What was Delta's total operating profit in 2025?",
     "SELECT SUM(f.operating_profit) FROM airline_finance f JOIN airlines a ON f.carrier = a.carrier WHERE a.airline_name = 'Delta Air Lines'"),
    ("Which airline had the most mishandled bags in total?",
     "SELECT a.airline_name, SUM(b.mishandled_baggage) AS n FROM baggage b JOIN airlines a ON b.carrier = a.carrier GROUP BY a.airline_name ORDER BY n DESC LIMIT 1"),
    ("What is the average fare from Boston to Miami?",
     "SELECT ROUND(SUM(avg_fare * sample_passengers) / SUM(sample_passengers), 2) FROM fares WHERE origin = 'BOS' AND dest = 'MIA'"),
    ("How many flights were flown on Christmas Day?",
     "SELECT COUNT(*) FROM flights f JOIN holidays h ON f.flight_date = h.holiday_date WHERE h.holiday_name = 'Christmas Day'"),
    ("How many passengers did Spirit Airlines carry in total?",
     "SELECT SUM(r.passengers) FROM route_traffic r JOIN airlines a ON r.carrier = a.carrier WHERE a.airline_name = 'Spirit Airlines'"),
    ("Which airline burned the most fuel in gallons?",
     "SELECT a.airline_name, SUM(f.total_gallons) AS g FROM airline_fuel f JOIN airlines a ON f.carrier = a.carrier GROUP BY a.airline_name ORDER BY g DESC LIMIT 1"),
    ("How many consumer submissions did Frontier get in April?",
     "SELECT c.submissions FROM complaints c JOIN airlines a ON c.carrier = a.carrier WHERE a.airline_name = 'Frontier Airlines' AND c.month = 4"),
]

# Few-shot mode uses these fixed examples (indexes into EXAMPLES): one single-table, one group, two joins.
FEWSHOT_IDX = [0, 2, 1, 4]
