
import pandas as pd
import os

DATA_PATH = r"..\ridgeline_data_pack (2)"

for i in range(1, 9):

    station = f"S{i:02d}"

    file_path = os.path.join(
        DATA_PATH, "data", f"{station}.csv"
    )

    df = pd.read_csv(file_path)

    df["timestamp_utc"] = pd.to_datetime(
        df["timestamp_utc"]
    )

    print("\n" + "=" * 50)
    print("STATION:", station)
    print("=" * 50)

    # 1. Record count
    print("Total records:", len(df))

    # 2. Duplicate timestamps
    duplicates = df["timestamp_utc"].duplicated().sum()
    print("Duplicate timestamps:", duplicates)

    # 3. Missing timestamps
    expected = pd.date_range(
        start="2025-03-01 00:00",
        end="2025-04-11 23:50",
        freq="10min"
    )

    actual = pd.DatetimeIndex(df["timestamp_utc"])

    missing = expected.difference(actual)

    print("Missing timestamps:", len(missing))

    if len(missing) > 0:
        print("First missing timestamps:")
        print(missing[:10])

    # 4. Numerical summary
    print("\nNumerical summary:")
    print(df.describe().round(2))

    # 5. Check humidity outside physical percentage range
    invalid_humidity = df[
        (df["rh_pct"] < 0) |
        (df["rh_pct"] > 100)
    ]

    print("\nInvalid humidity records:",
          len(invalid_humidity))

    # 6. Check invalid wind direction
    invalid_wind = df[
        (df["wind_dir_deg"] < 0) |
        (df["wind_dir_deg"] >= 360)
    ]

    print("Invalid wind direction records:",
          len(invalid_wind))

    # 7. Check negative rainfall
    negative_rain = df[df["rain_mm"] < 0]

    print("Negative rainfall records:",
          len(negative_rain))

print("\nANALYSIS COMPLETED")
