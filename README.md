Rashita Gomes
rashitagomes149@gmail.com
Video Link: https://drive.google.com/file/d/1rar7LvH7mDplZ0-MvRyPx_UHdD_L1g_R/view?usp=sharing

Run: python checker.py

## How to Run

1. Download or clone the repository.
2. Open the project folder in VS Code or a terminal.
3. Activate the Python virtual environment, if required.
4. Run the command shown at the top of this README.

Make sure the required data folders and CSV files are in their expected locations before running the script.

## Checks

- **Station checks:** Reads the station details and checks that the station information is available.
- **Weather data checks:** Looks for missing values, readings outside expected limits, unusual changes, and duplicate records.
- **GPS checks:** Examines GPS records, checks NMEA sentence validity and coordinates, and compares reported positions with registered station locations.
- **Timestamp checks:** Looks for duplicate timestamps and possible differences between logger time and GPS time.
- **Maintenance review:** Uses the maintenance log to understand whether reported issues may be related to repairs, replacements, or other station events.
- **Flag summary:** Records suspicious readings and issues so they can be investigated further.

## What I Did Not Get To

- Confirm the calibration of replacement sensors using a reference instrument.
- Verify the cause of every GPS position or timestamp issue.
- Recover missing observations from S08.
- Confirm whether all provisional readings are accurate using independent reference data.

