# influx_config.py
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

# Configuration
ORG = "iit_bh"
TOKEN = "68mdhRBrEQT1b14bQ4VtbBnm7m9qeByVCcf4PlVGq20Mk5pZEhJwLZU5hiCIsVavjEBpmelxmb8jQ6Fq6RV7Rg=="
URL = "http://localhost:8086"
BUCKET = "CVAH_L2"

# Initialize Client
client = InfluxDBClient(url=URL, token=TOKEN, timeout=25000)
write_api = client.write_api(write_options=SYNCHRONOUS)

# Export relevant variables
__all__ = ["write_api", "Point", "BUCKET", "ORG"]
