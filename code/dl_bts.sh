#!/bin/bash
# Download BTS on-time data for 2024, 12 months in parallel, with resume.
YEAR=${1:-2025}
cd "$(dirname "$0")/data/raw"
for m in $(seq 1 12); do
  curl -s -L -C - --retry 5 -o bts_${YEAR}_$m.zip "https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_${YEAR}_$m.zip" &
done
wait
echo done > bts_done.flag
