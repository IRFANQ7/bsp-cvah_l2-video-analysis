# import cv2
# import torch
# import time 
# import statistics
# from ultralytics import YOLO
# from collections import deque
# from redis_config import get_config
# from influx_config import write_api, Point, BUCKET as bucket, ORG as org
# from alert import show_alert, show_rod_vibration_alert, show_short_metal_alert
# import datetime
# import redis

# # Redis setup
# r = redis.Redis(host='localhost', port=6379, decode_responses=False)

# # === Global Configuration ===
# model = None
# class_names = ['Rod', 'flapper', 'A', 'B', 'C']
# device = 'cuda' if torch.cuda.is_available() else 'cpu'

# config = None
# profile_data = None

# # Tracking variables
# last_x_C = None
# last_mm_shift = None

# # Alert Timing (for rod vibration)
# last_threshold_exceed_time = None
# threshold_time_ms = 500  # 0.5 second

# # Buffers for Rod Statistics
# center_x_values = []
# center_y_values = []
# stat_sample_size = 100

# # FPS & Moving Average
# last_frame_time = time.time_ns()
# moving_avg_buffer = deque()
# target_time_period = 1  # seconds

# # Rod presence tracking
# rod_currently_visible = False
# detection_segments = []
# detection_start_time = None
# absence_counter = 0
# fps_fallback = 30

# # Billet track
# first_billet_skipped = False

# ###### ------ ROD VIBRATION (buffer for analysis / optional alert) ------- 
# norm_buffer = deque(maxlen=20)
# MIN_SAMPLES_FOR_VIB = 10
# VIB_AMP_THRESHOLD = 0.25   # vibration amplitude threshold (tune later)

# ###### ------ FLAPPER ALERT COOLDOWN ------- 
# last_flapper_alert_time = 0
# FLAPPER_ALERT_COOLDOWN = 2.0  # seconds

# ###### ------ DIVERTER TIMING PARAMETERS ------- 
# DIV_2A_X = 350       # generic safe values – tune later
# DIV_2B_X = 450

# last_diverter_state = None
# diverter_switch_start_time = None
# MAX_SWITCH_TIME = 2.0          # slow switching alert
# MIN_SWITCH_TIME = 0.2          # fast switching alert
# last_diverter_timing_alert_time = 0
# DIVERTER_TIMING_ALERT_COOLDOWN = 2.0  # seconds


# # ======================= MILL STATUS =======================

# def is_mill_stopped():
#     """
#     Abhi ke liye mill stop logic disable kar diya hai taaki
#     tracker hamesha chale. Agar Redis ka mill_status use karna ho,
#     to neeche ka code uncomment karke use kar sakte ho.
#     """
#     return False

#     # status = r.get('mill_status')
#     # if status is None:
#     #     return False
#     # if isinstance(status, bytes):
#     #     status = status.decode()
#     # return status == 'True'


# # ======================= FPS CALC =======================

# def calculate_fps():
#     global last_frame_time
#     current_time = time.time_ns()
#     time_diff = (current_time - last_frame_time) / 1_000_000_000
#     fps = 1 / time_diff if time_diff > 0 else 0
#     last_frame_time = current_time
#     return fps


# # ======================= MODEL INIT =======================

# def initialize_detection(profile_size, model_weights):
#     global model, config, profile_data

#     config = get_config()
#     if not config:
#         raise RuntimeError("Failed to load configuration!")

#     profile_data = config["profiles"].get(profile_size, {})
#     if not profile_data:
#         raise ValueError(f"Profile '{profile_size}' not found in config.")

#     model_paths = config.get("models", {})
#     model_path = model_paths.get(model_weights)
#     if not model_path:
#         raise ValueError(f"Model weights {model_weights} not found in config.")

#     print(f'Loading Detection Model from {model_path}...')
#     model = YOLO(model_path)
#     model.to(device)
#     print(f"Model running on {device.upper()}.")


# # ======================= MAIN FUNCTION =======================

# def detect_objects(image, profile_size=None, model_weights=None):
#     global model, last_x_C, last_mm_shift, last_threshold_exceed_time
#     global rod_currently_visible, detection_start_time, detection_segments, absence_counter
#     global first_billet_skipped, norm_buffer
#     global last_flapper_alert_time
#     global last_diverter_state, diverter_switch_start_time, last_diverter_timing_alert_time

#     mm_shift = 0 

#     # ----- Frame load -----
#     if isinstance(image, str):
#         frame = cv2.imread(image)
#     else:
#         frame = image

#     if frame is None:
#         raise ValueError("Invalid image input.")

#     # ----- Model init -----
#     if model is None:
#         if not profile_size or not model_weights:
#             raise ValueError("Profile size and model weights required for initialization.")
#         initialize_detection(profile_size, model_weights)

#     # ----- Mill status check -----
#     if is_mill_stopped():
#         return frame

#     # ----- Config from profile -----
#     static_base_coordinates = profile_data.get("static_base_coordinates", [])
#     vertical_movement_acceptable = profile_data.get("vertical_movement_acceptable", None)
#     vertical_movement_threshold = profile_data.get("vertical_movement_threshold", None)
#     mm_shift_threshold = profile_data.get("mm_shift_threshold", None)

#     # ----- YOLO Inference -----
#     results = model(frame, conf=0.5, verbose=False)
#     detections = results[0].boxes

#     center_C = None
#     rod_detected = False

#     # ==================== LOOP: ALL DETECTIONS ====================

#     for detection in detections:
#         x1, y1, x2, y2 = map(int, detection.xyxy[0])
#         class_id = int(detection.cls)
#         class_label = class_names[class_id] if class_id < len(class_names) else f"Class {class_id}"

#         # ----------------- ROD -----------------
#         if class_label == 'Rod':
#             rod_detected = True
#             center_x = (x1 + x2) // 2
#             center_y = (y1 + y2) // 2

#             cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 1)

#             fps = calculate_fps()
#             window_size = int(fps * target_time_period)
#             moving_avg_buffer.append(center_x)
#             if len(moving_avg_buffer) > window_size:
#                 moving_avg_buffer.popleft()

#             moving_avg_center_x = sum(moving_avg_buffer) / len(moving_avg_buffer) if moving_avg_buffer else 0

#             box_height = max(1, y2 - y1)
#             normalized_y = center_y / box_height
#             norm_buffer.append(normalized_y)

#             if len(norm_buffer) >= MIN_SAMPLES_FOR_VIB:
#                 vib_amp = max(norm_buffer) - min(norm_buffer)

#                 if vib_amp > VIB_AMP_THRESHOLD:
#                     if last_threshold_exceed_time is None:
#                         last_threshold_exceed_time = time.time_ns()
#                     elif time.time_ns() - last_threshold_exceed_time >= threshold_time_ms * 1_000_000:
#                         # show_rod_vibration_alert(profile_size, float(vib_amp))
#                         last_threshold_exceed_time = None
#                 else:
#                     last_threshold_exceed_time = None

#             write_api.write(bucket=bucket, org=org, record=[
#                 Point("rod_alignment").field("center_x", center_x).time(time.time_ns()),
#                 Point("rod_alignment_MA").field("moving_avg_center_x", int(moving_avg_center_x)).time(time.time_ns()),
#                 Point("rod_vibration").field("center_y", center_y).time(time.time_ns())
#             ])

#             center_x_values.append(center_x)
#             center_y_values.append(center_y)

#             if len(center_y_values) >= stat_sample_size:
#                 write_api.write(bucket=bucket, org=org, record=[
#                     Point("rod_vibration_stats").field("mean_y", float(statistics.mean(center_y_values)))
#                                                  .field("std_y", statistics.stdev(center_y_values))
#                                                  .field("min_y", min(center_y_values)).field("max_y", max(center_y_values))
#                                                  .time(time.time_ns()),
#                     Point("rod_alignment_stats").field("mean_x", float(statistics.mean(center_x_values)))
#                                                  .field("std_x", statistics.stdev(center_x_values))
#                                                  .field("min_x", min(center_x_values)).field("max_x", max(center_x_values))
#                                                  .time(time.time_ns())
#                 ])
#                 center_x_values.clear()
#                 center_y_values.clear()

#         # ----------------- FLAPPER -----------------
#         elif class_label == 'flapper':
#             center_x = (x1 + x2) // 2
#             top_y = y1

#             cv2.line(frame, (x1, y1), (x2, y1), (0, 255, 0), 2)

#             if static_base_coordinates:
#                 base_x = int(static_base_coordinates[0])
#                 base_y = int(static_base_coordinates[1])

#                 cv2.circle(frame, (base_x, base_y), 4, (0, 0, 255), -1)

#                 vertical_distance = abs(top_y - base_y)

#                 if vertical_movement_acceptable is not None and vertical_distance > vertical_movement_acceptable:
#                     # print(f"247 --> Flapper abnormal: Distance {vertical_distance} > Acceptable {vertical_movement_acceptable}")
#                     write_api.write(bucket=bucket, org=org, record=[
#                         Point("flapper_track").field("vertical_distance", vertical_distance).time(time.time_ns())
#                     ])

#                     now = time.time()
#                     if now - last_flapper_alert_time > FLAPPER_ALERT_COOLDOWN:
#                         show_alert(
#                             profile_size,
#                             "Flapper is abnormal!",
#                             float(vertical_movement_acceptable),
#                             float(vertical_distance)
#                         )
#                         last_flapper_alert_time = now

#         # ----------------- DIVERTER C -----------------
#         elif class_label == 'C':
#             center_C = ((x1 + x2) // 2, (y1 + y2) // 2)
#             cv2.circle(frame, center_C, 5, (0, 0, 255), -1)

#     # ==================== DIVERTER SHIFT (mm) ====================

#     if center_C:
#         x_C = center_C[0]

#         if last_x_C is not None:
#             mm_shift = abs((x_C - last_x_C) / 0.90)
#             rounded_mm_shift = round(mm_shift, 2)

#             if mm_shift > 0 and rounded_mm_shift != round(last_mm_shift or 0, 2):
#                 write_api.write(bucket=bucket, org=org, record=[
#                     Point("diverter_movement_mm").field("shift_mm", rounded_mm_shift).time(time.time_ns())
#                 ])
#                 last_mm_shift = mm_shift

#                 if mm_shift_threshold is not None and rounded_mm_shift > mm_shift_threshold:
#                     show_alert(
#                         profile_size,
#                         "Diverter Shift (mm)",
#                         float(mm_shift_threshold),
#                         float(rounded_mm_shift)
#                     )

#         last_x_C = x_C

#         if x_C < DIV_2A_X:
#             current_state = "2A"
#         elif x_C > DIV_2B_X:
#             current_state = "2B"
#         else:
#             current_state = "MID"

#         now = time.time()

#         if last_diverter_state in ("2A", "2B") and current_state == "MID":
#             if diverter_switch_start_time is None:
#                 diverter_switch_start_time = now

#         if last_diverter_state == "2A" and current_state == "2B":
#             if diverter_switch_start_time:
#                 duration = now - diverter_switch_start_time

#                 if now - last_diverter_timing_alert_time > DIVERTER_TIMING_ALERT_COOLDOWN:
#                     if duration > MAX_SWITCH_TIME:
#                         show_alert(profile_size, "Diverter Slow (2A→2B)", float(MAX_SWITCH_TIME), float(duration))
#                     elif duration < MIN_SWITCH_TIME:
#                         show_alert(profile_size, "Diverter Fast (2A→2B)", float(MIN_SWITCH_TIME), float(duration))
#                     last_diverter_timing_alert_time = now

#                 diverter_switch_start_time = None

#         if last_diverter_state == "2B" and current_state == "2A":
#             if diverter_switch_start_time:
#                 duration = now - diverter_switch_start_time

#                 if now - last_diverter_timing_alert_time > DIVERTER_TIMING_ALERT_COOLDOWN:
#                     if duration > MAX_SWITCH_TIME:
#                         show_alert(profile_size, "Diverter Slow (2B→2A)", float(MAX_SWITCH_TIME), float(duration))
#                     elif duration < MIN_SWITCH_TIME:
#                         show_alert(profile_size, "Diverter Fast (2B→2A)", float(MIN_SWITCH_TIME), float(duration))
#                     last_diverter_timing_alert_time = now

#                 diverter_switch_start_time = None

#         last_diverter_state = current_state

#     # ==================== ROD PRESENCE TRACKING ====================

#     current_time_sec = time.time()
#     fps_now = calculate_fps() or fps_fallback
#     frame_threshold = int(fps_now * 0.5)

#     if rod_detected:
#         if not rod_currently_visible:
#             detection_start_time = current_time_sec
#             rod_currently_visible = True
#         absence_counter = 0
#     else:
#         norm_buffer.clear()
#         last_threshold_exceed_time = None

#         if rod_currently_visible:
#             absence_counter += 1
#             if absence_counter >= frame_threshold:
#                 rod_currently_visible = False
#                 end_time = time.time()
#                 if detection_start_time:
#                     duration = end_time - detection_start_time

#                     if first_billet_skipped:
#                         write_api.write(bucket=bucket, org=org, record=[
#                             Point("rod_billet_duration").field("duration_sec", float(duration)).time(time.time_ns())
#                         ])
#                     else:
#                         first_billet_skipped = True

#                 detection_start_time = None
#                 absence_counter = 0

#     return frame
# import cv2
# import torch
# import time 
# import statistics
# from ultralytics import YOLO
# from collections import deque
# from redis_config import get_config
# from influx_config import write_api, Point, BUCKET as bucket, ORG as org
# from alert import show_alert, show_rod_vibration_alert, show_short_metal_alert
# import datetime
# import redis
# # Redis setup
# r = redis.Redis(host='localhost', port=6379, decode_responses=False)

# # === Global Configuration ===
# model = None
# class_names = ['Rod', 'flapper', 'A', 'B', 'C']
# device = 'cuda' if torch.cuda.is_available() else 'cpu'

# config = None
# profile_data = None

# # Tracking variables
# last_x_C = None
# last_mm_shift = None
# prev_gray = None
# prev_points = None

# # Alert Timing
# last_threshold_exceed_time = None
# threshold_time_ms = 500  # 1 second

# # Buffers for Rod Statistics
# center_x_values = []
# center_y_values = []
# stat_sample_size = 100

# # FPS & Moving Average
# last_frame_time = time.time_ns()
# moving_avg_buffer = deque()
# target_time_period = 1  # seconds

# # Rod presence tracking
# rod_currently_visible = False
# detection_segments = []
# detection_start_time = None
# absence_counter = 0
# fps_fallback = 30

# # Billet track
# first_billet_skipped = False

# ###### ------ ROD VIBRATION FIXED THRESHOLDS ------- 
# SAFE_MIN = 0.45
# SAFE_MAX = 0.55

# HARD_MIN = 0.40
# HARD_MAX = 0.60



# def is_mill_stopped():
#     status = r.get('mill_status')
#     return status == 'True'


# def calculate_fps():
#     global last_frame_time
#     current_time = time.time_ns()
#     time_diff = (current_time - last_frame_time) / 1_000_000_000
#     fps = 1 / time_diff if time_diff > 0 else 0
#     last_frame_time = current_time
#     return fps


# def initialize_detection(profile_size, model_weights):
#     global model, config, profile_data

#     config = get_config()
#     if not config:
#         raise RuntimeError("Failed to load configuration!")

#     profile_data = config["profiles"].get(profile_size, {})
#     if not profile_data:
#         raise ValueError(f"Profile '{profile_size}' not found in config.")

#     model_paths = config.get("models", {})
#     model_path = model_paths.get(model_weights)
#     if not model_path:
#         raise ValueError(f"Model weights {model_weights} not found in config.")

#     print(f'Loading Detection Model from {model_path}...')
#     model = YOLO(model_path)
#     model.to(device)
#     print(f"Model running on {device.upper()}.")


# def detect_objects(image, profile_size=None, model_weights=None):
#     global model, last_x_C, prev_gray, prev_points, last_mm_shift, last_threshold_exceed_time
#     global rod_currently_visible, detection_start_time, detection_segments, absence_counter
#     global first_billet_skipped
#     mm_shift = 0 

#     if isinstance(image, str):
#         frame = cv2.imread(image)
#     else:
#         frame = image

#     if frame is None:
#         raise ValueError("Invalid image input.")

#     if model is None:
#         if not profile_size or not model_weights:
#             raise ValueError("Profile size and model weights required for initialization.")
#         initialize_detection(profile_size, model_weights)

#     if is_mill_stopped():
#         print("🛑 Mill stopped. Skipping frame.")
#         return frame

#     static_base_coordinates = profile_data.get("static_base_coordinates", [])
#     vertical_movement_acceptable = profile_data.get("vertical_movement_acceptable", None)
#     vertical_movement_threshold = profile_data.get("vertical_movement_threshold", None)
#     mm_shift_threshold = profile_data.get("mm_shift_threshold", None)

#     results = model(frame, conf=0.5, verbose=False)
#     detections = results[0].boxes

#     center_C = None
#     rod_detected = False

#     for detection in detections:
#         x1, y1, x2, y2 = map(int, detection.xyxy[0])
#         class_id = int(detection.cls)
#         class_label = class_names[class_id] if class_id < len(class_names) else f"Class {class_id}"

#         if class_label == 'Rod':
#             rod_detected = True
#             center_x = (x1 + x2) // 2
#             center_y = (y1 + y2) // 2
#             cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 1)

#             fps = calculate_fps()
#             window_size = int(fps * target_time_period)
#             moving_avg_buffer.append(center_x)
#             if len(moving_avg_buffer) > window_size:
#                 moving_avg_buffer.popleft()

#             moving_avg_center_x = sum(moving_avg_buffer) / len(moving_avg_buffer) if moving_avg_buffer else 0
            
#             # print(f"Rod detected at X: {center_x}, Y: {center_y} | Moving Avg X: {moving_avg_center_x:.2f}")

#             # --------------------------------------------------------
#             # ROD VIBRATION USING NORMALIZED CENTER-Y (final solution)
#             # --------------------------------------------------------

#             # Compute bounding box height
#             box_height = max(1, y2 - y1)   # prevent division by zero

#             # Normalize Y (heat: removes forward/backward movement)
#             normalized_y = center_y / box_height

#             # print(f"Rod detected at X: {center_x}, Y: {center_y}, NormY: {normalized_y:.3f}")

#             # Rod vibration alert (using normalized thresholds from config)
#             if normalized_y < HARD_MIN or normalized_y > HARD_MAX:

#                 # Start timing when deviation first detected
#                 if last_threshold_exceed_time is None:
#                     last_threshold_exceed_time = time.time_ns()

#                 # Trigger alert after sustained time
#                 elif time.time_ns() - last_threshold_exceed_time >= threshold_time_ms * 1_000_000:

#                     print(f"🔥 Rod vibration ALERT! NormalizedY={normalized_y:.3f}")
#                     # show_rod_vibration_alert(profile_size, normalized_y)
#                     last_threshold_exceed_time = None

#             else:
#                 # Reset only when normalized Y is fully back in safe zone
#                 if SAFE_MIN <= normalized_y <= SAFE_MAX:
#                     last_threshold_exceed_time = None


#             # Rod vibration alert
#             if (
#                 center_y > 285 or 
#                 (265 <= center_y <= 270) or 
#                 (253 <= center_y <= 258) or 
#                 center_y < 240
#             ):
#                 if last_threshold_exceed_time is None:
#                     last_threshold_exceed_time = time.time_ns()
#                 elif time.time_ns() - last_threshold_exceed_time >= threshold_time_ms * 1_000_000:
#                     show_rod_vibration_alert(profile_size, center_y)
#                     last_threshold_exceed_time = None
#             else:
#                 last_threshold_exceed_time = None



#             # Influx writes
#             write_api.write(bucket=bucket, org=org, record=[
#                 Point("rod_alignment").field("center_x", center_x).time(time.time_ns()),
#                 Point("rod_alignment_MA").field("moving_avg_center_x", int(moving_avg_center_x)).time(time.time_ns()),
#                 Point("rod_vibration").field("center_y", center_y).time(time.time_ns())
#             ])

#             center_x_values.append(center_x)
#             center_y_values.append(center_y)

#             if len(center_y_values) >= stat_sample_size:
#                 write_api.write(bucket=bucket, org=org, record=[
#                     Point("rod_vibration_stats").field("mean_y", float(statistics.mean(center_y_values)))
#                                                  .field("std_y", statistics.stdev(center_y_values))
#                                                  .field("min_y", min(center_y_values)).field("max_y", max(center_y_values))
#                                                  .time(time.time_ns()),
#                     Point("rod_alignment_stats").field("mean_x", float(statistics.mean(center_x_values)))
#                                                  .field("std_x", statistics.stdev(center_x_values))
#                                                  .field("min_x", min(center_x_values)).field("max_x", max(center_x_values))
#                                                  .time(time.time_ns())
#                 ])
#                 center_x_values.clear()
#                 center_y_values.clear()

#         elif class_label == 'flapper':
#             center_x = (x1 + x2) // 2
#             top_y = y1
#             cv2.line(frame, (x1, y1), (x2, y1), (0, 255, 0), 2)

#             if static_base_coordinates:
#                 cv2.circle(frame, (int(static_base_coordinates[0]), int(static_base_coordinates[1])), 
#                           4, (0, 0, 255), -1)
#                 vertical_distance = abs(top_y - static_base_coordinates[1])
#                 if vertical_movement_acceptable is not None and vertical_distance > vertical_movement_acceptable:
#                     write_api.write(bucket=bucket, org=org, record=[
#                         Point("flapper_track").field("vertical_distance", vertical_distance).time(time.time_ns())
#                     ])
#                 # if vertical_distance > 50:
#                 #     show_alert(profile_size, "Flapper is abnormal!", 50, float(vertical_distance))

#         elif class_label == 'C':
#             center_C = ((x1 + x2) // 2, (y1 + y2) // 2)
#             cv2.circle(frame, center_C, 5, (0, 0, 255), -1)

#     # Calculate diverter shift
#     if center_C:
#         x_C = center_C[0]
#         if last_x_C is not None:
#             mm_shift = abs((x_C - last_x_C) / 0.90)
#             rounded_mm_shift = round(mm_shift, 2)

#             if mm_shift > 0 and rounded_mm_shift != round(last_mm_shift or 0, 2):
#                 # print('DIVERTER SHIFT:', rounded_mm_shift)
#                 write_api.write(bucket=bucket, org=org, record=[
#                     Point("diverter_movement_mm").field("shift_mm", rounded_mm_shift).time(time.time_ns())
#                 ])
#                 last_mm_shift = mm_shift
#         last_x_C = x_C

#         # if mm_shift > 30:
#         #     show_alert(profile_size , "Diverter Shift", 20, mm_shift)

#     # Rod presence tracking
#     current_time_sec = time.time()
#     fps = calculate_fps() or fps_fallback
#     frame_threshold = int(fps * 0.5)

#     if rod_detected:
#         if not rod_currently_visible:
#             detection_start_time = current_time_sec
#             rod_currently_visible = True
#             print(f"🟢 Rod appeared at {datetime.datetime.fromtimestamp(current_time_sec).strftime('%H:%M:%S')}")
#         absence_counter = 0
#     else:
#         if rod_currently_visible:
#             absence_counter += 1
#             if absence_counter >= frame_threshold:
#                 rod_currently_visible = False
#                 end_time = time.time()
#                 if detection_start_time:
#                     detection_segments.append((detection_start_time, end_time))

#                     idx = len(detection_segments)
#                     start_str = time.strftime('%H:%M:%S', time.gmtime(detection_start_time))
#                     end_str = time.strftime('%H:%M:%S', time.gmtime(end_time))

#                     fmt = "%H:%M:%S"
#                     start_dt = datetime.datetime.strptime(start_str, fmt)
#                     end_dt = datetime.datetime.strptime(end_str, fmt)
#                     duration = (end_dt - start_dt).total_seconds()

#                     print(f"🔴 Rod disappeared")
#                     print(f"{idx}. Start: {start_str} → End: {end_str} | Duration: {duration:.2f} sec")
                    
#                     # ✅ Push billet duration to InfluxDB (skip first)
#                     if first_billet_skipped:
#                         write_api.write(bucket=bucket, org=org, record=[
#                             Point("rod_billet_duration").field("duration_sec", float(duration)).time(time.time_ns())
#                         ])
#                         print(f"📥 Duration written to InfluxDB: {duration:.2f} sec")
#                         # if duration < 20:
#                         #     show_short_metal_alert(int(duration) , profile_size)
#                     else:
#                         print("⏭️ First billet duration skipped.")
#                         first_billet_skipped = True

#                 detection_start_time = None
#                 absence_counter = 0


#     return frame





#20/01/2026
import cv2
import torch
import time
import statistics
from ultralytics import YOLO
from collections import deque
from redis_config import get_config
from influx_config import write_api, Point, BUCKET as bucket, ORG as org
from alert import show_alert
import redis
import threading
from datetime import datetime
# ==================== GLOBALS ====================
model = None
device = 'cuda' if torch.cuda.is_available() else 'cpu'
class_names = ['Rod', 'flapper', 'A', 'B', 'C']

# Redis
r = redis.Redis(host='localhost', port=6379, decode_responses=False)

# Tracking
last_x_C = None
last_mm_shift = None
last_threshold_exceed_time = None
rod_currently_visible = False
detection_start_time = None
absence_counter = 0
first_billet_skipped = False
last_flapper_alert_time = 0
last_diverter_state = None
diverter_switch_start_time = None
last_diverter_timing_alert_time = 0

# Buffers
center_x_values, center_y_values = [], []
stat_sample_size = 100
moving_avg_buffer = deque()
target_time_period = 1
norm_buffer = deque(maxlen=20)
MIN_SAMPLES_FOR_VIB = 10
VIB_AMP_THRESHOLD = 0.25  # rod vibration threshold (alert deactivated)
fps_fallback = 30

# Diverter constants
DIV_2A_X = 350
DIV_2B_X = 450
MAX_SWITCH_TIME = 2.0
MIN_SWITCH_TIME = 0.2
FLAPPER_ALERT_COOLDOWN = 2.0
DIVERTER_TIMING_ALERT_COOLDOWN = 2.0
threshold_time_ms = 500  # rod vibration timing (alert deactivated)

# ==================== HELPER FUNCTIONS ====================

def is_mill_stopped():
    return False  # Mill stop logic disabled

last_frame_time = time.time_ns()
def calculate_fps():
    global last_frame_time
    current_time = time.time_ns()
    time_diff = (current_time - last_frame_time) / 1_000_000_000
    fps = 1 / time_diff if time_diff > 0 else 0
    last_frame_time = current_time
    return fps

def initialize_detection(profile_size, model_weights):
    global model, config, profile_data
    config = get_config()
    if not config:
        raise RuntimeError("Failed to load Redis configuration!")
    profile_data = config["profiles"].get(profile_size)
    if not profile_data:
        raise ValueError(f"Profile '{profile_size}' not found in config.")
    model_paths = config.get("models", {})
    model_path = model_paths.get(model_weights)
    if not model_path:
        raise ValueError(f"Model weights '{model_weights}' not found in config.")
    print(f"[INFO] Loading model from {model_path}...")
    model = YOLO(model_path)
    model.to(device)
    print(f"[INFO] Model running on {device.upper()}")


   # ==================== CAMERA TEMPERATURE PUSH ====================
def push_camera_temperature_cvah_l2(camera, profile_size, interval=5):
    """
    Continuously push camera temperature to InfluxDB for Grafana visualization.
    """
    camera_id = "700011121343"  # Your camera ID
    error_count = 0
    max_errors_before_pause = 5

    while True:
        try:
            # Read temperature from camera
            temperature = float(camera.f.DeviceTemperature.Get())
            print(f"[{camera_id}] 🌡️ Temperature: {temperature:.2f}°C")

            # Create InfluxDB point
            point = (
                Point("camera_temperature")  # Measurement name
                .tag("camera_id", camera_id)
                .tag("profile_size", profile_size)
                .field("temperature", temperature)
                .time(datetime.utcnow())
            )

            # Write to InfluxDB bucket
            write_api.write(bucket="CVAH_L2", org=org, record=point)
            error_count = 0  # reset error counter on success
        except Exception as e:
            error_count += 1
            print(f"[{camera_id}] ⚠️ Temperature/InfluxDB error: {e}")

        # Sleep: longer if repeated errors
        time.sleep(interval if error_count < max_errors_before_pause else interval * 2)


# ==================== MAIN DETECTION FUNCTION ====================

def detect_objects(image, profile_size=None, model_weights=None):
    global model, last_x_C, last_mm_shift, last_threshold_exceed_time
    global rod_currently_visible, detection_start_time, absence_counter
    global first_billet_skipped, norm_buffer, last_flapper_alert_time
    global last_diverter_state, diverter_switch_start_time, last_diverter_timing_alert_time

    mm_shift = 0

    # Load frame
    frame = cv2.imread(image) if isinstance(image, str) else image
    if frame is None:
        raise ValueError("Invalid image input")

    # Initialize model if needed
    if model is None:
        if not profile_size or not model_weights:
            raise ValueError("Profile size and model weights required for initialization")
        initialize_detection(profile_size, model_weights)

    if is_mill_stopped():
        return frame

    # Profile thresholds
    static_base_coordinates = profile_data.get("static_base_coordinates", [])
    vertical_movement_acceptable = profile_data.get("vertical_movement_acceptable")
    mm_shift_threshold = profile_data.get("mm_shift_threshold")

    # YOLO inference
    results = model(frame, conf=0.5, verbose=False)
    detections = results[0].boxes

    center_C = None
    rod_detected = False

    # ==================== LOOP DETECTIONS ====================
    for det in detections:
        x1, y1, x2, y2 = map(int, det.xyxy[0])
        class_id = int(det.cls)
        class_label = class_names[class_id] if class_id < len(class_names) else f"Class{class_id}"

        # ----- Rod -----
        if class_label == 'Rod':
            rod_detected = True
            center_x = (x1 + x2) // 2
            center_y = (y1 + y2) // 2
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 1)

            # Moving average
            fps = calculate_fps() or fps_fallback
            window_size = int(fps * target_time_period)
            moving_avg_buffer.append(center_x)
            if len(moving_avg_buffer) > window_size:
                moving_avg_buffer.popleft()

            moving_avg_center_x = sum(moving_avg_buffer) / len(moving_avg_buffer) if moving_avg_buffer else center_x

            # Rod vibration buffer (alert disabled)
            box_height = max(1, y2 - y1)
            normalized_y = center_y / box_height
            norm_buffer.append(normalized_y)

            # InfluxDB writes
            try:
                write_api.write(bucket=bucket, org=org, record=[
                    Point("rod_alignment").field("center_x", center_x).time(time.time_ns()),
                    Point("rod_alignment_MA").field("moving_avg_center_x", int(moving_avg_center_x)).time(time.time_ns()),
                    Point("rod_vibration").field("center_y", center_y).time(time.time_ns())
                ])
            except Exception as e:
                print("[ERROR] InfluxDB rod write failed:", e)

            # Rod stats
            center_x_values.append(center_x)
            center_y_values.append(center_y)
            if len(center_y_values) >= stat_sample_size:
                try:
                    write_api.write(bucket=bucket, org=org, record=[
                        Point("rod_vibration_stats").field("mean_y", float(statistics.mean(center_y_values)))
                                                     .field("std_y", statistics.stdev(center_y_values))
                                                     .field("min_y", min(center_y_values))
                                                     .field("max_y", max(center_y_values))
                                                     .time(time.time_ns()),
                        Point("rod_alignment_stats").field("mean_x", float(statistics.mean(center_x_values)))
                                                    .field("std_x", statistics.stdev(center_x_values))
                                                    .field("min_x", min(center_x_values))
                                                    .field("max_x", max(center_x_values))
                                                    .time(time.time_ns())
                    ])
                except Exception as e:
                    print("[ERROR] InfluxDB rod stats write failed:", e)
                center_x_values.clear()
                center_y_values.clear()

        # ----- Flapper -----
        elif class_label == 'flapper' and static_base_coordinates:
            center_x = (x1 + x2) // 2
            top_y = y1
            base_x, base_y = map(int, static_base_coordinates)
            vertical_distance = abs(top_y - base_y)

            # Draw flapper top line
            cv2.line(frame, (x1, y1), (x2, y1), (0, 255, 0), 2)
            # Draw line from base to top
            cv2.line(frame, (base_x, base_y), (center_x, top_y), (0, 255, 255), 2)

            # Show threshold and distance
            color = (0, 0, 255) if vertical_movement_acceptable and vertical_distance > vertical_movement_acceptable else (0, 255, 0)
            cv2.putText(
                frame,
                f'Dist: {vertical_distance} / Thres: {vertical_movement_acceptable}',
                (base_x, base_y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2
            )

            # Alert if exceeded
            if vertical_movement_acceptable and vertical_distance > vertical_movement_acceptable:
                now = time.time()
                if now - last_flapper_alert_time > FLAPPER_ALERT_COOLDOWN:
                    print(f"[ALERT] Flapper abnormal! Distance={vertical_distance}, Threshold={vertical_movement_acceptable}")
                    show_alert(profile_size, "Flapper abnormal!", float(vertical_movement_acceptable), float(vertical_distance))
                    last_flapper_alert_time = now

            # InfluxDB
            try:
                write_api.write(bucket=bucket, org=org, record=[
                    Point("flapper_track").field("vertical_distance", vertical_distance).time(time.time_ns())
                ])
            except Exception as e:
                print("[ERROR] InfluxDB flapper write failed:", e)

        # ----- Diverter C -----
        elif class_label == 'C':
            center_C = ((x1 + x2) // 2, (y1 + y2) // 2)
            cv2.circle(frame, center_C, 5, (0, 0, 255), -1)

    # ==================== Diverter movement ====================
    if center_C:
        x_C = center_C[0]
        if last_x_C is not None:
            mm_shift = abs((x_C - last_x_C) / 0.90)
            rounded_mm_shift = round(mm_shift, 2)
            if mm_shift > 0 and rounded_mm_shift != round(last_mm_shift or 0, 2):
                try:
                    write_api.write(bucket=bucket, org=org, record=[
                        Point("diverter_movement_mm").field("shift_mm", rounded_mm_shift).time(time.time_ns())
                    ])
                except Exception as e:
                    print("[ERROR] Diverter write failed:", e)
                last_mm_shift = mm_shift
                if mm_shift_threshold and rounded_mm_shift > mm_shift_threshold:
                    show_alert(profile_size, "Diverter Shift (mm)", float(mm_shift_threshold), float(rounded_mm_shift))
        last_x_C = x_C

        # Diverter state detection
        if x_C < DIV_2A_X:
            current_state = "2A"
        elif x_C > DIV_2B_X:
            current_state = "2B"
        else:
            current_state = "MID"

        now = time.time()
        if last_diverter_state in ("2A", "2B") and current_state == "MID" and diverter_switch_start_time is None:
            diverter_switch_start_time = now

        # Diverter timing alerts
        if last_diverter_state == "2A" and current_state == "2B" and diverter_switch_start_time:
            duration = now - diverter_switch_start_time
            if now - last_diverter_timing_alert_time > DIVERTER_TIMING_ALERT_COOLDOWN:
                if duration > MAX_SWITCH_TIME:
                    show_alert(profile_size, "Diverter Slow (2A→2B)", float(MAX_SWITCH_TIME), float(duration))
                elif duration < MIN_SWITCH_TIME:
                    show_alert(profile_size, "Diverter Fast (2A→2B)", float(MIN_SWITCH_TIME), float(duration))
                last_diverter_timing_alert_time = now
            diverter_switch_start_time = None

        if last_diverter_state == "2B" and current_state == "2A" and diverter_switch_start_time:
            duration = now - diverter_switch_start_time
            if now - last_diverter_timing_alert_time > DIVERTER_TIMING_ALERT_COOLDOWN:
                if duration > MAX_SWITCH_TIME:
                    show_alert(profile_size, "Diverter Slow (2B→2A)", float(MAX_SWITCH_TIME), float(duration))
                elif duration < MIN_SWITCH_TIME:
                    show_alert(profile_size, "Diverter Fast (2B→2A)", float(MIN_SWITCH_TIME), float(duration))
                last_diverter_timing_alert_time = now
            diverter_switch_start_time = None

        last_diverter_state = current_state

    # ==================== Rod presence tracking ====================
    current_time_sec = time.time()
    fps_now = calculate_fps() or fps_fallback
    frame_threshold = int(fps_now * 0.5)

    if rod_detected:
        if not rod_currently_visible:
            detection_start_time = current_time_sec
            rod_currently_visible = True
        absence_counter = 0
    else:
        norm_buffer.clear()
        last_threshold_exceed_time = None
        if rod_currently_visible:
            absence_counter += 1
            if absence_counter >= frame_threshold:
                rod_currently_visible = False
                end_time = time.time()
                if detection_start_time:
                    duration = end_time - detection_start_time
                    if first_billet_skipped:
                        try:
                            write_api.write(bucket=bucket, org=org, record=[
                                Point("rod_billet_duration").field("duration_sec", float(duration)).time(time.time_ns())
                            ])
                        except Exception as e:
                            print("[ERROR] Rod billet duration write failed:", e)
                    else:
                        first_billet_skipped = True
                detection_start_time = None
                absence_counter = 0

    return frame
