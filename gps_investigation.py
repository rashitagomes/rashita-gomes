
import csv
import math
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
GPS_DIR = BASE_DIR / "gps"
STATIONS_FILE = BASE_DIR / "stations.csv"

OUTPUT_DIR = BASE_DIR / "gps_results"
OUTPUT_DIR.mkdir(exist_ok=True)

MAX_DISTANCE_KM = 1.0
MAX_TIME_DIFFERENCE_SECONDS = 120


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def convert_coordinates(value, direction):
    """Convert NMEA coordinates (DDMM.MMMM) to decimal degrees."""

    if not value or not direction:
        return None

    try:
        degrees_digits = 2 if direction in ("N", "S") else 3

        degrees = float(value[:degrees_digits])
        minutes = float(value[degrees_digits:])

        decimal = degrees + minutes / 60

        if direction in ("S", "W"):
            decimal = -decimal

        return decimal

    except (ValueError, IndexError):
        return None


def check_checksum(sentence):
    """Validate the NMEA checksum."""

    if "*" not in sentence:
        return False

    try:
        data, checksum = sentence.split("*", 1)

        calculated = 0

        for character in data[1:]:
            calculated ^= ord(character)

        return calculated == int(checksum[:2], 16)

    except (ValueError, IndexError):
        return False


def haversine_distance(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates in kilometres."""

    if None in (lat1, lon1, lat2, lon2):
        return None

    earth_radius = 6371

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 2 * earth_radius * math.asin(math.sqrt(a))


# --------------------------------------------------
# LOAD STATION REFERENCE DATA
# --------------------------------------------------

stations = {}

with open(STATIONS_FILE, "r", newline="", encoding="utf-8") as file:

    reader = csv.DictReader(file)

    for row in reader:

        stations[row["station_id"]] = {
            "name": row["name"],
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "elevation": float(row["elevation_m"])
        }


# --------------------------------------------------
# GPS INVESTIGATION
# --------------------------------------------------

all_records = []
station_summaries = []

for gps_file in sorted(GPS_DIR.glob("*.nmea")):

    station_id = gps_file.stem

    if station_id not in stations:
        print(f"Skipping unknown station: {station_id}")
        continue

    reference = stations[station_id]

    print(f"\nInvestigating {station_id} - {reference['name']}")

    counts = Counter()
    flags = Counter()

    valid_coordinates = []
    distances = []
    time_differences = []

    with open(gps_file, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            line = line.strip()

            if not line:
                continue

            counts["total_lines"] += 1

            if "," not in line:
                counts["malformed_lines"] += 1
                continue

            logger_text, sentence = line.split(",", 1)

            try:
                logger_time = datetime.strptime(
                    logger_text, "%Y-%m-%d %H:%M:%S"
                )
            except ValueError:
                counts["invalid_logger_timestamps"] += 1
                continue

            fields = sentence.split(",")

            if not fields:
                continue

            sentence_type = fields[0]

            if sentence_type == "$GPRMC":
                counts["RMC_records"] += 1

            elif sentence_type == "$GPGGA":
                counts["GGA_records"] += 1

            else:
                counts["other_records"] += 1
                continue

            checksum_valid = check_checksum(sentence)

            if checksum_valid:
                counts["valid_checksums"] += 1
            else:
                counts["invalid_checksums"] += 1

            record = {
                "station_id": station_id,
                "line_number": line_number,
                "logger_timestamp": logger_text,
                "sentence_type": sentence_type,
                "checksum_valid": checksum_valid,
                "gps_timestamp": "",
                "gps_status": "",
                "fix_quality": "",
                "satellites": "",
                "latitude": "",
                "longitude": "",
                "distance_from_station_km": "",
                "altitude_m": "",
                "time_difference_seconds": "",
                "flags": ""
            }

            record_flags = []

            # --------------------------------------
            # PARSE RMC
            # --------------------------------------

            if sentence_type == "$GPRMC":

                if len(fields) < 10:
                    counts["malformed_RMC"] += 1
                    record_flags.append("MALFORMED_RMC")

                else:
                    gps_time = fields[1]
                    status = fields[2]

                    latitude = convert_coordinates(
                        fields[3], fields[4]
                    )

                    longitude = convert_coordinates(
                        fields[5], fields[6]
                    )

                    gps_date = fields[9]

                    record["gps_status"] = status

                    if status == "A":
                        counts["valid_RMC_status"] += 1
                    else:
                        counts["invalid_RMC_status"] += 1
                        record_flags.append("INVALID_RMC_STATUS")

                    try:
                        gps_datetime = datetime.strptime(
                            gps_date + gps_time,
                            "%d%m%y%H%M%S.%f"
                        )

                        record["gps_timestamp"] = (
                            gps_datetime.isoformat(sep=" ")
                        )

                        difference = abs(
                            (gps_datetime - logger_time).total_seconds()
                        )

                        record["time_difference_seconds"] = difference
                        time_differences.append(difference)

                        if difference > MAX_TIME_DIFFERENCE_SECONDS:
                            record_flags.append("TIME_MISMATCH")
                            flags["time_mismatch"] += 1

                    except ValueError:
                        record_flags.append("INVALID_GPS_TIMESTAMP")
                        flags["invalid_gps_timestamp"] += 1

                    if latitude is not None and longitude is not None:

                        record["latitude"] = latitude
                        record["longitude"] = longitude

                        distance = haversine_distance(
                            latitude,
                            longitude,
                            reference["lat"],
                            reference["lon"]
                        )

                        record["distance_from_station_km"] = distance

                        distances.append(distance)

                        if status == "A":
                            valid_coordinates.append(
                                (latitude, longitude)
                            )

                        if distance > MAX_DISTANCE_KM:
                            record_flags.append("LOCATION_MISMATCH")
                            flags["location_mismatch"] += 1

                    else:
                        record_flags.append("INVALID_COORDINATES")
                        flags["invalid_coordinates"] += 1

            # --------------------------------------
            # PARSE GGA
            # --------------------------------------

            elif sentence_type == "$GPGGA":

                if len(fields) < 10:
                    counts["malformed_GGA"] += 1
                    record_flags.append("MALFORMED_GGA")

                else:
                    latitude = convert_coordinates(
                        fields[2], fields[3]
                    )

                    longitude = convert_coordinates(
                        fields[4], fields[5]
                    )

                    try:
                        fix_quality = int(fields[6])
                    except ValueError:
                        fix_quality = -1

                    try:
                        satellites = int(fields[7])
                    except ValueError:
                        satellites = 0

                    try:
                        altitude = float(fields[9])
                    except ValueError:
                        altitude = None

                    record["fix_quality"] = fix_quality
                    record["satellites"] = satellites

                    record["altitude_m"] = (
                        altitude if altitude is not None else ""
                    )

                    if fix_quality > 0:
                        counts["valid_GGA_fixes"] += 1
                    else:
                        counts["invalid_GGA_fixes"] += 1
                        record_flags.append("NO_GPS_FIX")

                    if satellites < 4:
                        record_flags.append("LOW_SATELLITE_COUNT")
                        flags["low_satellite_count"] += 1

                    if latitude is not None and longitude is not None:

                        record["latitude"] = latitude
                        record["longitude"] = longitude

                        distance = haversine_distance(
                            latitude,
                            longitude,
                            reference["lat"],
                            reference["lon"]
                        )

                        record["distance_from_station_km"] = distance
                        distances.append(distance)

                        if fix_quality > 0:
                            valid_coordinates.append(
                                (latitude, longitude)
                            )

                        if distance > MAX_DISTANCE_KM:
                            record_flags.append("LOCATION_MISMATCH")
                            flags["location_mismatch"] += 1

                    else:
                        record_flags.append("INVALID_COORDINATES")
                        flags["invalid_coordinates"] += 1

                    if altitude is not None:

                        elevation_difference = abs(
                            altitude - reference["elevation"]
                        )

                        if elevation_difference > 100:
                            record_flags.append(
                                "ELEVATION_DIFFERENCE_OVER_100M"
                            )

            record["flags"] = "; ".join(record_flags)

            if record_flags:
                flags["records_with_flags"] += 1

            all_records.append(record)

    # ----------------------------------------------
    # CHECK DUPLICATE LOGGER TIMESTAMPS
    # ----------------------------------------------

    # Count duplicates separately for RMC and GGA

    sentence_timestamps = defaultdict(list)

    for record in all_records:
        if record["station_id"] == station_id:
            sentence_timestamps[record["sentence_type"]].append(
                record["logger_timestamp"]
            )

    duplicate_timestamps = 0

    for timestamps in sentence_timestamps.values():
        timestamp_counts = Counter(timestamps)

        duplicate_timestamps += sum(
            count - 1
            for count in timestamp_counts.values()
            if count > 1
        )

    # ----------------------------------------------
    # STATION SUMMARY
    # ----------------------------------------------

    average_distance = (
        sum(distances) / len(distances)
        if distances else None
    )

    max_distance = max(distances) if distances else None

    average_time_difference = (
        sum(time_differences) / len(time_differences)
        if time_differences else None
    )

    summary = {
        "station_id": station_id,
        "station_name": reference["name"],
        **counts,
        "duplicate_logger_timestamps": duplicate_timestamps,
        "records_with_flags": flags["records_with_flags"],
        "location_mismatch": flags["location_mismatch"],
        "time_mismatch": flags["time_mismatch"],
        "invalid_coordinates": flags["invalid_coordinates"],
        "low_satellite_count": flags["low_satellite_count"],
        "average_distance_km": average_distance,
        "maximum_distance_km": max_distance,
        "average_time_difference_seconds": average_time_difference,
        "valid_coordinate_records": len(valid_coordinates)
    }

    station_summaries.append(summary)

    print(f"RMC records: {counts['RMC_records']}")
    print(f"GGA records: {counts['GGA_records']}")
    print(f"Invalid checksums: {counts['invalid_checksums']}")
    print(f"Location mismatches: {flags['location_mismatch']}")
    print(f"Time mismatches: {flags['time_mismatch']}")
    print(f"Duplicate timestamps: {duplicate_timestamps}")
    print(f"Records with flags: {flags['records_with_flags']}")


# --------------------------------------------------
# SAVE DETAILED RECORDS
# --------------------------------------------------

if all_records:

    with open(
        OUTPUT_DIR / "gps_detailed_results.csv",
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=all_records[0].keys()
        )

        writer.writeheader()
        writer.writerows(all_records)


# --------------------------------------------------
# SAVE STATION SUMMARY
# --------------------------------------------------

if station_summaries:

    with open(
        OUTPUT_DIR / "gps_station_summary.csv",
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=station_summaries[0].keys()
        )

        writer.writeheader()
        writer.writerows(station_summaries)


print("\n====================================")
print("GPS INVESTIGATION COMPLETED")
print("====================================")
print(f"Stations investigated: {len(station_summaries)}")
print(f"Detailed results: {OUTPUT_DIR / 'gps_detailed_results.csv'}")
print(f"Station summary: {OUTPUT_DIR / 'gps_station_summary.csv'}")
