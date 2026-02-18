import time
from datetime import datetime
from influx_config import write_api, Point, BUCKET, ORG

def push_camera_temperature_cvah_l2(camera, profile_size, interval=5):
    """
    Continuously read camera temperature and push to InfluxDB (CVAH_L2).
    
    :param camera: Bumer camera object
    :param profile_size: Profile size string ('10mm', '12mm', etc.)
    :param interval: Interval between reads (seconds)
    """
    camera_id = "700011121343"  # Your camera ID
    error_count = 0
    max_errors_before_pause = 5

    while True:
        try:
            # Read temperature
            temperature = camera.f.DeviceTemperature.Get()
            temperature = float(temperature)
            print(f"[{camera_id}] 🌡️ Temperature: {temperature:.2f}°C")

            # Push to InfluxDB
            point = (
                Point("camera_temperature_CVAH_L2")
                .tag("camera_id", camera_id)
                .tag("profile_size", profile_size)
                .field("temperature", temperature)
                .time(datetime.utcnow())
            )
            write_api.write(bucket=BUCKET, org=ORG, record=point)
            error_count = 0  # reset error count on success

        except Exception as e:
            error_count += 1
            print(f"[{camera_id}] ⚠️ Temperature/InfluxDB error: {e}")

        # Sleep before next read
        sleep_time = 5 if error_count < max_errors_before_pause else 10
        time.sleep(sleep_time)
