# push_influx_l2_copy.py (updated)
import os
import time
import pandas as pd
from influx_config import write_api, Point, BUCKET as bucket, ORG as org
from dotenv import load_dotenv
from fetch_data import get_initial_last_timestamp, get_time_diff, fetch_data, POSTGRES_TABLE, THRESHOLD_ROWS, ROWS_PER_SEC, DEV_MODE
import redis
r = redis.Redis(host='localhost', port=6379, decode_responses=False)


# Load environment variables
load_dotenv()

# Columns of interest
columns_of_interest = [
    "L2_DCVAH Act Position",
    "L2_DCVAH_Actual Torque",
    "L2_DCVAH_Actual Speed",
    "E36PLC01 Mat.det. HMD38 TWC2A entry",
    "E36PLC01 Mat.det. HMD39 TWC2B entry",
    "L2_PR1_ActTorque",
    "L2_PR2_ActTorque",
    "L2_PR3_ActTorque",
    "L2_PR4_ActTorque",
    "MAT_PRESENCE",
    "Ghost Rolling",
    "Loop_Height Stand 16-17",
    "Stand 16 downstream looper lifting command",
    "Discharging Pyrometer",
    "Furnace exit Desaler HMD"
]


try:
    # Initialize timestamp and time difference
    last_timestamp = get_initial_last_timestamp()
    time_diff = get_time_diff()
except Exception as e:
    print(f"❌ Failed to initialize timestamps: {e}")
    exit(1)

# Calculate delay based on sampling rate
DELAY_BETWEEN_BATCHES = THRESHOLD_ROWS / ROWS_PER_SEC  # 2 seconds


def check_mill_status(df):
    """
    Checks if the mill is on/off
    based on signals: MAT_PRESENCE [9.101], Ghost Rolling [9.226]
    Returns True if mill is stopped, False if running
    """
    MILL_STOPPED = False
    mp_true = df.query('`MAT_PRESENCE`==1')
    if not mp_true.empty:
        ghroll = mp_true.query('`Ghost Rolling`==1')
        if not ghroll.empty:  # gh=1 mp=1
            MILL_STOPPED = True
        else:
            MILL_STOPPED = False
    else:
        MILL_STOPPED = True
    return MILL_STOPPED

def prepare_points_batch(df):
    """Prepare a batch of points from dataframe in a vectorized way"""
    points = []
    for col in columns_of_interest:
        if col in df.columns:
            # Get non-null values and their corresponding timestamps
            valid_mask = pd.notna(df[col])
            valid_values = df[col][valid_mask]
            valid_times = df.index[valid_mask]
            
            for timestamp, value in zip(valid_times, valid_values):
                try:
                    point = (
                        Point("ibadata_measurement")
                        .tag("source_column", col.replace(" ", "_"))
                        .field(col.replace(" ", "_"), float(value))
                        .time(timestamp)
                    )
                    points.append(point)
                except (ValueError, TypeError):
                    continue
    return points

while True:
    try:
        # Fetch new data using the fetch_data function
        df, last_timestamp = fetch_data(last_timestamp, time_diff)

        mill_status = check_mill_status(df[['MAT_PRESENCE', 'Ghost Rolling']].copy())
        print(mill_status)
        r.set('mill_status', str(mill_status))
        
        
        # Filter only columns of interest
        df = df[columns_of_interest] if not df.empty else df
        
        if df.empty:
            print("⏳ No new data, waiting...")
            time.sleep(1)
            continue

        # Prepare and write points in batches
        points = prepare_points_batch(df)
        if points:
            write_api.write(bucket=bucket, org=org, record=points)
            print(f"✅ Pushed {len(points)} data points from {len(df)} rows. Last timestamp: {last_timestamp}")
        else:
            print("⚠️ No valid data points to push")

        time.sleep(DELAY_BETWEEN_BATCHES)

    except Exception as e:
        print("❌ Error occurred:", e)
        time.sleep(2)