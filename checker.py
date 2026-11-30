#!/usr/bin/env python3
"""Quality checker for the Aeron weather-station data pack.

Usage:
    python checker.py PATH_TO_DATA_PACK

Writes flags.csv to the current working directory.
Uses only the Python standard library.
"""

import argparse
import csv
import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

OUTPUT_FIELDS = [
    "station_id", "channel", "start_utc", "end_utc",
    "issue", "action", "note"
]

# Conservative, documented screening thresholds. These are review triggers,
# not universal sensor specifications.
GPS_MAX_DISTANCE_KM = 1.0
GPS_MAX_TIME_OFFSET_SECONDS = 120
PRESSURE_STEP_HPA = 5.0
TEMP_RAIL_LOW_C = -40.0
TEMP_RAIL_HIGH_C = 85.0


def parse_datetime(value):
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return None


def parse_nmea_datetime(date_value, time_value):
    for fmt in ("%d%m%y%H%M%S.%f", "%d%m%y%H%M%S"):
        try:
            return datetime.strptime(date_value + time_value, fmt)
        except ValueError:
            pass
    return None


def nmea_checksum_valid(sentence):
    if "*" not in sentence:
        return False
    try:
        payload, supplied = sentence.rsplit("*", 1)
        checksum = 0
        for char in payload[1:]:
            checksum ^= ord(char)
        return checksum == int(supplied[:2], 16)
    except (ValueError, IndexError):
        return False


def nmea_coordinate(value, hemisphere):
    if not value or hemisphere not in ("N", "S", "E", "W"):
        return None
    try:
        degree_digits = 2 if hemisphere in ("N", "S") else 3
        degrees = float(value[:degree_digits])
        minutes = float(value[degree_digits:])
        if not (0 <= minutes < 60):
            return None
        result = degrees + minutes / 60.0
        if hemisphere in ("S", "W"):
            result = -result
        return result
    except (ValueError, IndexError):
        return None


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def load_stations(pack_dir):
    path = pack_dir / "stations.csv"
    stations = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            sid = row.get("station_id", "").strip()
            if not sid:
                continue
            stations[sid] = {
                "name": row.get("name", sid),
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "elevation": float(row.get("elevation_m") or 0),
                "interval": int(float(row.get("logger_interval_min") or 10)),
                "installed": row.get("installed", ""),
            }
    return stations


def load_maintenance(pack_dir):
    path = pack_dir / "maintenance_log.md"
    entries = []
    if not path.exists():
        return entries
    pattern = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+(S\d+)\s+(.*)$")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = pattern.match(line.strip())
        if match:
            entries.append({
                "date": datetime.strptime(match.group(1), "%Y-%m-%d").date(),
                "station_id": match.group(2),
                "text": match.group(3).strip(),
            })
    return entries


def maintenance_context(entries, station_id, start, end):
    if not start or not end:
        return ""
    matches = []
    for entry in entries:
        if entry["station_id"] != station_id:
            continue
        day = entry["date"]
        if start.date() - timedelta(days=1) <= day <= end.date() + timedelta(days=1):
            matches.append(f"Maintenance note {day.isoformat()}: {entry['text']}")
    return " ".join(matches)


def add_flag(flags, station_id, channel, start, end, issue, action, note, maintenance=None):
    if isinstance(start, datetime):
        start_text = start.strftime("%Y-%m-%d %H:%M")
    else:
        start_text = str(start or "")
    if isinstance(end, datetime):
        end_text = end.strftime("%Y-%m-%d %H:%M")
    else:
        end_text = str(end or "")
    if maintenance and isinstance(start, datetime) and isinstance(end, datetime):
        context = maintenance_context(maintenance, station_id, start, end)
        if context:
            note = f"{note} {context}"
    flags.append({
        "station_id": station_id,
        "channel": channel,
        "start_utc": start_text,
        "end_utc": end_text,
        "issue": issue,
        "action": action,
        "note": note,
    })


def group_times(times, max_gap_minutes):
    """Yield (start, end, group) for chronologically adjacent flagged times."""
    values = sorted(set(times))
    if not values:
        return
    group = [values[0]]
    for value in values[1:]:
        if value - group[-1] <= timedelta(minutes=max_gap_minutes):
            group.append(value)
        else:
            yield group[0], group[-1], group
            group = [value]
    yield group[0], group[-1], group


def flag_timestamp_groups(flags, station_id, channel, times, gap, issue, action, note, maintenance):
    for start, end, _ in group_times(times, gap):
        add_flag(flags, station_id, channel, start, end, issue, action, note, maintenance)


def load_weather_csv(path):
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            timestamp = parse_datetime(row.get("timestamp_utc"))
            if timestamp is None:
                continue
            row["_dt"] = timestamp
            rows.append(row)
    return rows


def weather_checks(pack_dir, stations, maintenance, flags):
    data_dir = pack_dir / "data"
    files = sorted(data_dir.glob("*.csv"))
    station_rows = {}
    all_times = []

    for path in files:
        sid = path.stem
        if sid not in stations:
            continue
        rows = load_weather_csv(path)
        station_rows[sid] = rows
        all_times.extend(row["_dt"] for row in rows)

    if not all_times:
        raise ValueError(f"No timestamped weather CSV records found in {data_dir}")

    pack_start, pack_end = min(all_times), max(all_times)

    for sid, rows in station_rows.items():
        if not rows:
            continue
        rows.sort(key=lambda r: r["_dt"])
        interval = stations[sid]["interval"]

        # Duplicate timestamps: exact duplicates can be deduplicated; conflicting
        # values at the same timestamp need review and should not be averaged.
        by_time = defaultdict(list)
        for row in rows:
            by_time[row["_dt"]].append(row)
        exact_duplicate_times, conflicting_times = [], []
        for timestamp, same_time_rows in by_time.items():
            if len(same_time_rows) > 1:
                signatures = [tuple((k, v) for k, v in r.items() if k != "_dt") for r in same_time_rows]
                if all(sig == signatures[0] for sig in signatures[1:]):
                    exact_duplicate_times.append(timestamp)
                else:
                    conflicting_times.append(timestamp)
        flag_timestamp_groups(
            flags, sid, "all", exact_duplicate_times, interval + 1,
            "exact duplicate weather records", "correct",
            "Rows at these timestamps are identical; retain one copy and remove the extra copies.", maintenance
        )
        flag_timestamp_groups(
            flags, sid, "all", conflicting_times, interval + 1,
            "conflicting records share a timestamp", "exclude",
            "Different measurements occur at the same timestamp; do not average or choose a row without source verification.", maintenance
        )

        # Missing expected timestamps, including a missing tail, are checked
        # against the common time span covered by the pack's stations.
        installed = parse_datetime(stations[sid]["installed"] + " 00:00") if stations[sid]["installed"] else None
        expected_start = max(pack_start, installed) if installed else pack_start
        observed = set(by_time)
        missing = []
        current = expected_start
        while current <= pack_end:
            if current not in observed:
                missing.append(current)
            current += timedelta(minutes=interval)
        flag_timestamp_groups(
            flags, sid, "timestamp_utc", missing, interval + 1,
            "missing expected weather intervals", "exclude",
            f"Expected {interval}-minute timestamps are absent; leave these intervals missing rather than inventing values.", maintenance
        )

        # Physically invalid values and sensor-range checks.
        numeric_rules = {
            "rh_pct": (lambda x: x < 0 or x > 100, "relative humidity outside 0–100%", "exclude"),
            "pressure_hpa": (lambda x: x <= 0, "non-positive pressure", "exclude"),
            "wind_kmh": (lambda x: x < 0, "negative wind speed", "exclude"),
            "wind_dir_deg": (lambda x: x < 0 or x > 360, "wind direction outside 0–360 degrees", "exclude"),
            "rain_mm": (lambda x: x < 0, "negative rainfall", "exclude"),
            "ghi_wm2": (lambda x: x < 0, "negative solar irradiance", "exclude"),
        }
        for column, (invalid, issue, action) in numeric_rules.items():
            bad_times = []
            for row in rows:
                try:
                    value = float(row[column])
                except (KeyError, ValueError, TypeError):
                    continue
                if invalid(value):
                    bad_times.append(row["_dt"])
            flag_timestamp_groups(
                flags, sid, column, bad_times, interval + 1, issue, action,
                f"Values violate the basic physical range for {column}; exclude only the affected readings.", maintenance
            )

        # 360 degrees is a valid north direction; it is not flagged.

        # Repeated exact temperature rail values are treated as possible
        # sensor saturation/sentinel values, not as proof that all temperatures
        # outside a normal range are wrong.
        temp_values = []
        for row in rows:
            try:
                value = float(row["temp_c"])
            except (KeyError, ValueError, TypeError):
                continue
            if value in (TEMP_RAIL_LOW_C, TEMP_RAIL_HIGH_C):
                temp_values.append((row["_dt"], value))
        for rail in (TEMP_RAIL_LOW_C, TEMP_RAIL_HIGH_C):
            rail_times = [t for t, value in temp_values if value == rail]
            if len(rail_times) >= 2:
                flag_timestamp_groups(
                    flags, sid, "temp_c", rail_times, interval + 1,
                    "repeated temperature sensor boundary value", "exclude",
                    f"The exact boundary value {rail:g}°C repeats; this may be a sensor sentinel or saturation value. Exclude these readings pending sensor verification.", maintenance
                )

        # A sudden station-pressure step is a review trigger. A matching
        # maintenance entry is attached to the evidence when present.
        pressure_pairs = []
        previous = None
        # Use only timestamps with exactly one row. Conflicting duplicate
        # timestamps (such as a reboot/two-stream interval) must not create
        # artificial pressure jumps when rows are sorted next to each other.
        for timestamp in sorted(by_time):
            same_time_rows = by_time[timestamp]
            if len(same_time_rows) != 1:
                previous = None
                continue
            row = same_time_rows[0]
            try:
                value = float(row["pressure_hpa"])
            except (KeyError, ValueError, TypeError):
                previous = None
                continue
            if previous is not None:
                prev_time, prev_value = previous
                if timestamp - prev_time <= timedelta(minutes=interval * 2):
                    change = value - prev_value
                    if abs(change) >= PRESSURE_STEP_HPA:
                        pressure_pairs.append((timestamp, change))
            previous = (timestamp, value)
        for timestamp, change in pressure_pairs:
            direction = "increase" if change > 0 else "decrease"
            add_flag(
                flags, sid, "pressure_hpa", timestamp, timestamp,
                "abrupt station-pressure step", "keep",
                f"Pressure changed by {change:+.1f} hPa in one {interval}-minute interval. Review calibration and nearby-station evidence; do not automatically shift the series.",
                maintenance
            )


def gps_checks(pack_dir, stations, maintenance, flags):
    gps_dir = pack_dir / "gps"
    for path in sorted(gps_dir.glob("*.nmea")):
        sid = path.stem
        if sid not in stations:
            continue
        ref = stations[sid]
        checksum_bad, location_bad, time_bad, invalid_fix = [], [], [], []
        signed_offsets = []

        with path.open(encoding="utf-8-sig") as handle:
            for line_number, line in enumerate(handle, start=1):
                line = line.strip()
                if not line or "," not in line:
                    continue
                logger_text, sentence = line.split(",", 1)
                logger_time = parse_datetime(logger_text)
                if logger_time is None:
                    continue
                fields = sentence.split(",")
                if not fields:
                    continue
                kind = fields[0]
                if kind not in ("$GPRMC", "$GPGGA"):
                    continue

                if not nmea_checksum_valid(sentence):
                    checksum_bad.append(logger_time)

                lat = lon = None
                if kind == "$GPRMC" and len(fields) >= 10:
                    status = fields[2]
                    lat = nmea_coordinate(fields[3], fields[4])
                    lon = nmea_coordinate(fields[5], fields[6])
                    gps_time = parse_nmea_datetime(fields[9], fields[1])
                    if status != "A":
                        invalid_fix.append(logger_time)
                    if gps_time is not None:
                        signed_offsets.append((logger_time, (gps_time - logger_time).total_seconds()))
                        if abs((gps_time - logger_time).total_seconds()) > GPS_MAX_TIME_OFFSET_SECONDS:
                            time_bad.append(logger_time)
                elif kind == "$GPGGA" and len(fields) >= 10:
                    lat = nmea_coordinate(fields[2], fields[3])
                    lon = nmea_coordinate(fields[4], fields[5])
                    try:
                        fix_quality = int(fields[6])
                    except ValueError:
                        fix_quality = 0
                    if fix_quality == 0:
                        invalid_fix.append(logger_time)

                if lat is not None and lon is not None:
                    distance = haversine_km(lat, lon, ref["lat"], ref["lon"])
                    if distance > GPS_MAX_DISTANCE_KM:
                        location_bad.append((logger_time, distance))

        flag_timestamp_groups(
            flags, sid, "gps", checksum_bad, 120,
            "invalid NMEA checksum", "exclude",
            "NMEA checksum does not match the sentence contents; exclude the affected GPS sentence from positioning/time evidence.", maintenance
        )
        flag_timestamp_groups(
            flags, sid, "gps", [t for t, _ in location_bad], 120,
            "GPS position differs from station reference", "keep",
            f"GPS coordinates are more than {GPS_MAX_DISTANCE_KM:g} km from the installation coordinates. Verify the install sheet or receiver assignment before changing coordinates.", maintenance
        )
        # Detect a stable clock offset before deciding how to report time flags.
        large_offsets = [offset for _, offset in signed_offsets if abs(offset) > GPS_MAX_TIME_OFFSET_SECONDS]
        stable_offset = None
        matching_times = []
        if len(large_offsets) >= 3:
            rounded = [round(offset / 60) * 60 for offset in large_offsets]
            common_offset, count = Counter(rounded).most_common(1)[0]
            consistency = count / len(large_offsets)
            if abs(common_offset) > GPS_MAX_TIME_OFFSET_SECONDS and consistency >= 0.8:
                stable_offset = common_offset
                matching_times = [t for t, offset in signed_offsets if abs(offset - common_offset) <= 60]

        if stable_offset is None:
            flag_timestamp_groups(
                flags, sid, "gps", time_bad, 120,
                "GPS time differs from logger clock", "correct",
                "GPS RMC UTC and logger timestamps differ by more than the 120-second review threshold; investigate the offset before changing weather timestamps.", maintenance
            )
        flag_timestamp_groups(
            flags, sid, "gps", invalid_fix, 120,
            "GPS receiver reports invalid fix", "exclude",
            "RMC status or GGA fix quality indicates no valid GPS fix; do not use this sentence as a trusted position/time fix.", maintenance
        )

        # If a stable large offset exists, add one actionable clock correction
        # flag. This is inferred from GPS observations, not station ID.
        if stable_offset is not None and matching_times:
            start = min(matching_times)
            end = max(matching_times)
            correction = "add" if stable_offset > 0 else "subtract"
            hours = stable_offset / 3600
            add_flag(
                flags, sid, "timestamp_utc", start, end,
                "stable logger clock offset against GPS", "correct",
                f"At least 80% of mismatched RMC observations share an approximately {stable_offset / 60:.0f}-minute offset (GPS minus logger). If independently confirmed, {correction} {abs(hours):g} hour(s) to logger timestamps in this period; preserve the raw files.",
                maintenance
            )


def main():
    parser = argparse.ArgumentParser(description="Check a weather-station data pack and write flags.csv")
    parser.add_argument("pack_folder", help="Path to the extracted data pack folder")
    args = parser.parse_args()

    pack_dir = Path(args.pack_folder).expanduser().resolve()
    if not pack_dir.is_dir():
        parser.error(f"Data-pack folder does not exist: {pack_dir}")
    for required in ("stations.csv", "data", "gps"):
        if not (pack_dir / required).exists():
            parser.error(f"Missing required item in data pack: {required}")

    stations = load_stations(pack_dir)
    maintenance = load_maintenance(pack_dir)
    flags = []

    weather_checks(pack_dir, stations, maintenance, flags)
    gps_checks(pack_dir, stations, maintenance, flags)

    # Keep output deterministic and easy to review.
    flags.sort(key=lambda row: (row["station_id"], row["start_utc"], row["channel"], row["issue"]))
    output_path = Path.cwd() / "flags.csv"
    with output_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(flags)

    print("\n====================================")
    print("DATA QUALITY CHECK COMPLETED")
    print("====================================")
    print(f"Stations in reference file: {len(stations)}")
    print(f"Flags generated: {len(flags)}")
    print(f"Output: {output_path}")
    if flags:
        print("\nFlags by station:")
        for sid, count in sorted(Counter(row["station_id"] for row in flags).items()):
            print(f"  {sid}: {count}")


if __name__ == "__main__":
    main()
