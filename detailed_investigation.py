
import pandas as pd
import os

DATA_PATH = r"..\ridgeline_data_pack (2)"

def inspect_station(station):
    path = os.path.join(
        DATA_PATH, "data", f"{station}.csv"
    )

    df = pd.read_csv(path)
    df["timestamp_utc"] = pd.to_datetime(
        df["timestamp_utc"]
    )

    print("\n" + "=" * 60)
    print("STATION:", station)
    print("=" * 60)

    # S03: Extreme temperature
    if station == "S03":
        print("\nEXTREME TEMPERATURE READINGS")

        result = df[
            (df["temp_c"] <= -35) |
            (df["temp_c"] >= 40)
        ]

        print(result[
            ["timestamp_utc", "temp_c"]
        ].to_string(index=False))

    # S05: Invalid humidity
    if station == "S05":
        print("\nHUMIDITY ABOVE 100%")

        result = df[df["rh_pct"] > 100]

        print("Total:", len(result))
        print(result[
            ["timestamp_utc", "rh_pct"]
        ].to_string(index=False))

    # Wind direction
    print("\nWIND DIRECTION OUTSIDE 0-360")

    wind = df[
        (df["wind_dir_deg"] < 0) |
        (df["wind_dir_deg"] > 360)
    ]

    print(wind[
        ["timestamp_utc", "wind_dir_deg"]
    ].to_string(index=False))

    # S04: Unusually high rainfall
    if station == "S04":
        print("\nHIGHEST RAINFALL READINGS")

        print(
            df.nlargest(10, "rain_mm")[
                ["timestamp_utc", "rain_mm"]
            ].to_string(index=False)
        )

    # S06 and S08: Duplicate timestamps
    if station in ["S06", "S08"]:

        print("\nDUPLICATE TIMESTAMPS")

        duplicates = df[
            df["timestamp_utc"].duplicated(
                keep=False
            )
        ].sort_values("timestamp_utc")

        print("Duplicate rows:", len(duplicates))

        print(duplicates.head(20).to_string(index=False))

        # Missing expected timestamps
        expected = pd.date_range(
            "2025-03-01 00:00",
            "2025-04-11 23:50",
            freq="10min"
        )

        missing = expected.difference(
            pd.DatetimeIndex(df["timestamp_utc"].unique())
        )

        print("\nMISSING TIMESTAMPS")
        print("Total:", len(missing))
        print("First 30:", list(missing[:30]))

for station in [f"S{i:02d}" for i in range(1, 9)]:
    inspect_station(station)

print("\nDETAILED INVESTIGATION COMPLETE")
