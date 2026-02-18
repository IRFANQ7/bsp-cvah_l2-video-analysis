import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
import os
from datetime import timedelta, datetime
from retrying import retry
import time
from dotenv import load_dotenv

load_dotenv('/data1/Bsp_Video_Analysis/IBA-FETCH/.env')

PROFILE = os.environ['PROFILE']
POSTGRES_URL = os.environ['POSTGRES_URL']

@retry(stop_max_attempt_number=50, wait_fixed=3000)
def get_engine():
    try:
        engine = create_engine(POSTGRES_URL)
        print("CONNECTION TO DB ESTABLISHED\n\n")
        return engine
    except Exception as e:
        print(f"Connection failed, retrying... ({e})")
        raise

POSTGRES_ENGINE = get_engine()

DEV_MODE = True if os.environ['DEV_MODE'] == 'true' else False

if not DEV_MODE:
    POSTGRES_TABLE = os.environ['POSTGRES_TABLE_DEPLOY']
else:
    POSTGRES_TABLE = os.environ['POSTGRES_TABLE_DEV']

THRESHOLD_ROWS = 40 # 2s of data
ROWS_PER_SEC = 20 # 50ms sampling

def get_initial_last_timestamp():
    """
    the datastream that we receive from postgres is sorted based on timestamp,
    we need to fetch the latest timestamp so that on the next fetch of the datastream,
    we get the right time to continue the fetching from.
    """
    query = f'SELECT MAX("i_time") FROM {POSTGRES_TABLE}' if not DEV_MODE else f'SELECT MIN("i_time") FROM {POSTGRES_TABLE}'
    with POSTGRES_ENGINE.connect() as conn:
        result = conn.execute(text(query)).fetchone()
    
    if result[0] is not None:
        ts = result[0] - timedelta(seconds=(THRESHOLD_ROWS // ROWS_PER_SEC))
        print(result[0], ts)
        return ts
    else:
        return datetime.now() - timedelta(seconds=(THRESHOLD_ROWS // ROWS_PER_SEC))

def get_time_diff():
    """
    the IBA time is ahead of the datastream Time by some seconds
    we need to subtract the offset to sync with system time (current IST)
    """
    query = f'SELECT MAX("local_time")-now() FROM {POSTGRES_TABLE}' if not DEV_MODE else f'SELECT MIN("local_time")-now() FROM {POSTGRES_TABLE}'
    with POSTGRES_ENGINE.connect() as conn:
        result = conn.execute(text(query)).fetchone()

    if result[0] is not None:
        assert type(result[0]) == timedelta, 'invalid timedelta, something went wrong...'
        res = pd.to_timedelta(result[0])
        return res
    else:
        return timedelta(seconds=int(os.environ['IBA_OFFSET_SEC']))



# def fetch_data(timestamp, time_diff):
#     """Fetch data, waiting until THRESHOLD_ROWS are available."""
#     print(f"LAST TIME STAMP: {timestamp}")

#     while True:
#         query = text(f'SELECT * FROM {POSTGRES_TABLE} WHERE "i_time" > :timestamp ORDER BY "i_time" LIMIT {THRESHOLD_ROWS}')

#         try:
#             with Session(POSTGRES_ENGINE) as session: # Use Session for proper context management
#                 result = session.execute(query, {"timestamp": timestamp})
#                 rows = result.fetchall()
#                 result.close() # Important: Close the cursor explicitly
#                 row_count = len(rows)

#             if row_count == THRESHOLD_ROWS:
#                 df = pd.DataFrame(rows, columns=result.keys()) # use result.keys after closing the cursor

#                 df.rename(columns={'i_time': 'Time'}, inplace=True)
#                 df.drop(columns=['local_time'], inplace=True, errors='ignore')

#                 df = df.replace({r'^t(rue)?$': 1, r'^f(alse)?$': 0, r'^T$': 1, r'^F$': 0}, regex=True)
#                 df = df.loc[:, ~df.columns.duplicated()]

#                 if 'index' in df.columns:
#                     df.drop(['index'], axis=1, inplace=True)

#                 df.set_index('Time', inplace=True)
#                 last_timestamp = df.index.max()
                
#                 if not DEV_MODE:
#                     df.index = df.index - time_diff
#                 return df, last_timestamp

#             elif row_count == 0:
#                 print("No new data, sleeping...")
#             # else:
#             #     print(f"Only {row_count} rows fetched, waiting for more data.")

#         except Exception as e:
#             print(f"Error executing query: {e}") #Print full exception for debugging
#             time.sleep(5)
#             continue # Important: continue the loop on error to retry

#         time.sleep(0.2)  # Wait before retrying



def fetch_data(timestamp, time_diff):
    """
    fetch latest THRESHOLD_ROWS data from POSTGRES stream
    update the timestamp to latest from the new datastream
    """
    # print(f"LAST TIME STAMP: {timestamp}")
    query = f'SELECT * FROM {POSTGRES_TABLE} WHERE "i_time" > %s ORDER BY "i_time"'# LIMIT {THRESHOLD_ROWS}'
    MIN_REQUIRED_ROWS = 45
    while True:
        xt=time.time()
        df = pd.read_sql_query(query, POSTGRES_ENGINE, params=(timestamp,))
        # print(
        #     'one query runtime:',
        #     time.time()-xt,
        #     'fetched rows',len(df),
        #     df['i_time'].to_list()[0],
        #     df['i_time'].to_list()[-1],
        #     df['i_time'].to_list()[-1]-df['i_time'].to_list()[0]
        # )
        if len(df) >= MIN_REQUIRED_ROWS:
            break
        else:
            time.sleep(0.01)

    df.rename(columns={'i_time': 'Time'}, inplace=True)
    df.drop(columns=['local_time'], inplace=True)
    replace_dict = {
        True: 1, False: 0,
        'f': 0, 't': 1,
        'false': 0, 'true': 1,
        'False': 0, 'True': 1,
        'F': 0, 'T': 1,
    }
    df.replace(replace_dict, inplace=True)
    # df = df.replace({True: 1, False: 0})
    # df.replace({'f': 0, 't': 1}, inplace=True)
    # df.replace({'false': 0, 'true': 1}, inplace=True)
    # df.replace({'False': 0, 'True': 1}, inplace=True)
    # df.replace({'F': 0, 'T': 1}, inplace=True)
    df = df.loc[:, ~df.columns.duplicated()]

    if 'index' in df.columns:
        df.drop(['index'], axis=1, inplace=True)

    # Update the last timestamp processed
    df.set_index('Time', inplace=True)
    # df = df.sort_index()
    last_timestamp = df.index.copy().max()

    # index_diff = df.index.to_series().diff().dropna().to_list()
    # print(set(index_diff))

    # the IBA time is ahead of the datastream Time by some seconds
    # we need to subtract the offset to sync with system time (current IST)
    if not DEV_MODE:
        df.index = df.index - time_diff
    # index_diff = df.index.to_series().diff().dropna().to_list()
    # print(set(index_diff))

    return df, last_timestamp