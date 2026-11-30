
import pandas as pd
import os

# Change this path if your dataset is stored elsewhere
DATA_PATH = r"..\ridgeline_data_pack (2)"

print("\n========== STATION DETAILS ==========")

stations = pd.read_csv(os.path.join(DATA_PATH, "stations.csv"))
print(stations.to_string(index=False))

print("\n========== WEATHER DATA ==========")

for i in range(1, 9):
    station = f"S{i:02d}"
    file_path = os.path.join(DATA_PATH, "data", f"{station}.csv")

    df = pd.read_csv(file_path)

    print(f"\n--- {station} ---")
    print("Columns:", df.columns.tolist())
    print("Total records:", len(df))
    print(df.head(3).to_string(index=False))
    print("\nMissing values:")
    print(df.isnull().sum())

print("\n========== GPS DATA ==========")

for i in range(1, 9):
    station = f"S{i:02d}"
    file_path = os.path.join(DATA_PATH, "gps", f"{station}.nmea")

    print(f"\n--- {station} ---")

    with open(file_path, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file):
            if line_number == 5:
                break
            print(line.strip())

print("\n========== INSPECTION COMPLETE ==========")
