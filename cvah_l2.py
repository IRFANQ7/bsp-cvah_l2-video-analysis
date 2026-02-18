# import sys
# import threading
# import time
# import queue
# import neoapi
# import cv2
# import numpy as np
# import os
# from datetime import datetime
# from video_analysis import detect_objects 
# import argparse 
# from flask import Flask, Response
# from influx_config import write_api, Point, BUCKET as bucket, ORG as org
# from waitress import serve

# # Add Flask app setup
# app = Flask(__name__)

# class MemoryMode:
#     cpu = cv2.USAGE_ALLOCATE_HOST_MEMORY
#     gpu = cv2.USAGE_ALLOCATE_DEVICE_MEMORY
#     shared = cv2.USAGE_ALLOCATE_SHARED_MEMORY

# class CamBuffer(neoapi.BufferBase):
#     """Implementation for user buffer mode"""
#     def __init__(self, width, height, memtype):
#         neoapi.BufferBase.__init__(self)
#         self.memtype = memtype
#         if memtype == MemoryMode.cpu:
#             self.cpu_mat = np.ndarray((height, width, 1), np.uint8)
#             self.RegisterMemory(self.cpu_mat, width * height * 1)
#         else:
#             self.gpu_mat = cv2.UMat(height, width, cv2.CV_8UC1)
#             self.cpu_mat = self.gpu_mat.get()
#             self.RegisterMemory(self.cpu_mat, width * height * 1)

#     def __del__(self):
#         self.UnregisterMemory()

# class CameraProcessor:
#     def __init__(self, serialnumber, profile_size, model_weights):  
#         self._camera = neoapi.Cam()
#         self._camera.Connect(serialnumber)
#         self._camera.f.ExposureTime.Set(22000)
#         self._camera.DisableChunk()
#         self._pixelformat = self._camera.f.PixelFormat.Get()
#         self._identifier = serialnumber
#         self._video_writer = None
#         self._frames = 0
#         self._run = False
#         self._buffers = []
#         self._clip_duration = 2 * 60  # 2 minutes
#         self.profile_size = profile_size
#         self.model_weights = model_weights
#         self._latest_frame = None
#         self._frame_lock = threading.Lock()
#         self._base_directory = "/data1/Bsp_Video_Analysis/video_storage/Dog_House_L2"
#         self.frame_queue = queue.Queue(maxsize=10)
#         print(f"Camera Temperature: {self._camera.f.DeviceTemperature.Get()}°C")

#     def Setup(self, memtype):
#         cv2.ocl.setUseOpenCL(MemoryMode.cpu != memtype)
#         self._SetupBuffers(3, memtype)
#         self._camera.SetUserBufferMode()

#     def ProcessedFrames(self):
#         frames = self._frames
#         self._frames = 0
#         return frames
    
#     # def _MonitorTemperature(self):
#     #     error_count = 0
#     #     max_errors_before_pause = 5
#     #     while self._run:
#     #         try:
#     #             temperature = self._camera.f.DeviceTemperature.Get()
#     #             print(f"[{self._identifier}] 🌡️ Temperature: {temperature:.2f}°C")
#     #             point = (
#     #                 Point("camera_temperature")
#     #                 .tag("camera_id", self._identifier)
#     #                 .tag("profile_size", self.profile_size)
#     #                 .field("temperature", float(temperature))
#     #                 .time(datetime.utcnow())
#     #             )
#     #             write_api.write(bucket=bucket, org=org, record=point)
#     #             error_count = 0
#     #         except Exception as e:
#     #             error_count += 1
#     #             print(f"[{self._identifier}] ⚠️ Temperature/InﬂuxDB error: {e}")
#     #         time.sleep(5 if error_count < max_errors_before_pause else 10)

#     def Start(self):
#         self._run = True
#         self._detect_thread = threading.Thread(target=self._ProcessFrames)
#         self._process_thread = threading.Thread(target=self._ProcessDetection)
#         # self._temp_thread = threading.Thread(target=self._MonitorTemperature)
#         self._detect_thread.start()
#         self._process_thread.start()
#         # self._temp_thread.start()

#     def Stop(self):
#         self._run = False
#         if self._detect_thread.is_alive():
#             self._detect_thread.join()
#         if self._process_thread.is_alive():
#             self._process_thread.join()
#         if self._temp_thread.is_alive():
#             self._temp_thread.join()

#     def FreeCamBuffers(self):
#         while self._buffers:
#             self._camera.RevokeUserBuffer(self._buffers.pop())

#     def _SetupBuffers(self, count, memtype):
#         width = self._camera.f.Width.Get()
#         height = self._camera.f.Height.Get()
#         self.FreeCamBuffers()
#         for _ in range(count):
#             buf = CamBuffer(width, height, memtype)
#             self._buffers.append(buf)
#             self._camera.AddUserBuffer(buf)

#     def _ProcessFrames(self):
#         try:
#             self._InitializeVideoWriter()
#             first_frame_time = time.time()
#             frame_count = 0
#             max_frames_per_clip = 5400
#             while self._run:
#                 try:
#                     image = self._camera.GetImage()
#                     if image.IsEmpty():
#                         time.sleep(0.5)
#                         continue
#                     cambuf = image.GetUserBuffer()
#                     img_mat = cambuf.cpu_mat
#                     if self._pixelformat == neoapi.PixelFormat_BayerRG8:
#                         img_mat = cv2.cvtColor(img_mat, cv2.COLOR_BayerRG2RGB)
#                     frame = img_mat.copy()
#                     if not self.frame_queue.full():
#                         self.frame_queue.put(frame)
#                     if self._video_writer is not None:
#                         self._video_writer.write(frame)
#                         frame_count += 1
#                     self._frames += 1
#                     elapsed_time = time.time() - first_frame_time
#                     if elapsed_time >= self._clip_duration or frame_count >= max_frames_per_clip:
#                         self._video_writer.release()
#                         self._InitializeVideoWriter()
#                         first_frame_time = time.time()
#                         frame_count = 0
#                 except neoapi.NeoException as e:
#                     print(f"[{self._identifier}] 🚨 Camera offline: {e}. Retrying in 5 sec...")
#                     time.sleep(5)
#                     try:
#                         self._camera.Connect(self._identifier)
#                         print(f"[{self._identifier}] ✅ Reconnected to camera.")
#                     except Exception as reconnect_error:
#                         print(f"[{self._identifier}] ❌ Reconnect failed: {reconnect_error}")
#         except Exception as exc:
#             print(f"{self._identifier} Unexpected error in _ProcessFrames: {exc}")

#     def _ProcessDetection(self):
#         while self._run:
#             if not self.frame_queue.empty():
#                 frame = self.frame_queue.get()
#                 processed_frame = detect_objects(frame, self.profile_size, self.model_weights)
#                 with self._frame_lock:
#                     _, buffer = cv2.imencode('.jpg', processed_frame)
#                     self._latest_frame = buffer.tobytes()

#     def get_latest_frame(self):
#         with self._frame_lock:
#             return self._latest_frame

#     def _InitializeVideoWriter(self):
#         now = datetime.now()
#         folder_path = os.path.join(
#             self._base_directory,
#             str(now.year),
#             now.strftime("%B"),
#             f"{now.day:02d}",
#             self.profile_size,
#             f"{now.hour:02d}"
#         )
#         os.makedirs(folder_path, exist_ok=True)
#         video_filename = f'{now.strftime("%Y%m%d_%H%M%S")}.mp4'
#         video_path = os.path.join(folder_path, video_filename)
#         fourcc = cv2.VideoWriter_fourcc(*'mp4v')
#         self._video_writer = cv2.VideoWriter(
#             video_path, fourcc, 45,
#             (self._camera.f.Width.Get(), self._camera.f.Height.Get()),
#             isColor=True
#         )
#         if not self._video_writer.isOpened():
#             print(f"Error: Failed to initialize VideoWriter for {video_path}")
#             self._video_writer = None

# def GetGpuCapabilities():
#     memtypes = {MemoryMode.cpu: "cpu"}
#     if cv2.ocl.haveOpenCL():
#         memtypes[MemoryMode.gpu] = "gpu"
#     return memtypes

# def PrintMetrics(devices):
#     try:
#         while True:
#             time.sleep(1.0)
#             for device in devices:
#                 pass
#     except KeyboardInterrupt:
#         print("\nStopping metrics display... (Ctrl+C detected)")

# def RunProcessing(devices):
#     if devices:
#         print("Running on CPU only")
#         for device in devices:
#             device.Setup(MemoryMode.cpu)
#         for device in devices:
#             device.Start()
#         PrintMetrics(devices)
#         for device in devices:
#             device.Stop()

# def FreeDevices(devices):
#     while devices:
#         devices.pop().FreeCamBuffers()

# def parse_args():
#     parser = argparse.ArgumentParser(description="Rod Vibration Video Streaming and InfluxDB Integration")
#     parser.add_argument('--profile', type=str, required=True, choices=['10mm', '12mm', '16mm', '20mm', '40mm'])
#     parser.add_argument('--model_weights', type=str, required=True, choices=['10mm_weights', '12mm_weights', '16mm_weights', '20mm_weights', '40mm_weights'])
#     parser.add_argument('--serial', type=str, required=True)
#     return parser.parse_args()

# def FindDevices(args):
#     devices = []
#     all_serials = [device.GetSerialNumber() for device in neoapi.CamInfoList_Get()]
#     print("📷 Detected cameras:", all_serials)
#     for device_info in neoapi.CamInfoList_Get():
#         if device_info.GetSerialNumber() == args.serial:
#             try:
#                 cam = CameraProcessor(args.serial, args.profile, args.model_weights)
#                 devices.append(cam)
#                 print(f"✅ Connected to camera {args.serial}")
#             except neoapi.NeoException as exc:
#                 print(f"❌ Error connecting to camera {args.serial}: {exc}")
#             break
#     if not devices:
#         print(f"❌ No camera found with serial number: {args.serial}")
#     return devices

# def generate_frames(camera_processor):
#     while True:
#         frame = camera_processor.get_latest_frame()
#         if frame is not None:
#             yield (b'--frame\r\n'
#                    b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

# @app.route('/video_feed')
# def video_feed():
#     if not devices:
#         return "No camera connected", 404
#     return Response(generate_frames(devices[0]),
#                     mimetype='multipart/x-mixed-replace; boundary=frame')

# def main():
#     args = parse_args()
#     global devices
#     devices = FindDevices(args)
#     if not devices:
#         sys.exit(1)

#     processing_thread = threading.Thread(target=RunProcessing, args=(devices,))
#     processing_thread.daemon = True
#     processing_thread.start()

#     print("Video feed available at:")
#     print(" - http://localhost:8001/video_feed")
#     print(" - http://<your-ip>:8001/video_feed")

#     serve(app, host='0.0.0.0', port=8001)

#     FreeDevices(devices)
#     sys.exit(0)

# if __name__ == "__main__":
#     main()











import sys
import threading
import time
import queue
import neoapi
import requests
import cv2
import numpy as np
import os
from datetime import datetime
from video_analysis import detect_objects
import argparse
from flask import Flask, Response
from influx_config import write_api, Point, BUCKET as bucket, ORG as org
from waitress import serve



# ---------------- CONFIGURE ----------------
BOT_TOKEN = "8404616391:AAH8JcG-_mhE3jTBFLI17BGMdjbZ356jiRg"     # replace with your bot token
# CHAT_ID = "999249545"         # replace with your chat id
CHAT_ID = "-1003545291423"  
# ==============================
# TKINTER POPUP SYSTEM
# ==============================
import tkinter as tk

popup_queue = queue.Queue()
popup_active = False
popup_window = None

def send_telegram_alert(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        requests.post(url, json=payload, timeout=5, verify=False)
    except Exception as e:
        print("Telegram alert error:", e)


def popup_dispatcher():
    global popup_active, popup_window

    root = tk.Tk()
    root.withdraw()

    def check_queue():
        global popup_active, popup_window
        try:
            while True:
                event = popup_queue.get_nowait()

                if event["type"] == "show" and not popup_active:
                    popup_active = True
                    popup_window = tk.Toplevel(root)
                    popup_window.title("Camera Error Dog House L2")
                    popup_window.geometry("900x300")
                    popup_window.lift()
                    popup_window.attributes("-topmost", True)

                    label = tk.Label(
                        popup_window,
                        text=event["message"],
                        fg="red",
                        bg="white",
                        font=("Helvetica", 72, "bold"),
                        wraplength=850
                    )
                    label.pack(expand=True, fill="both", pady=40)

                elif event["type"] == "close" and popup_active:
                    if popup_window:
                        popup_window.destroy()
                    popup_active = False
                    popup_window = None

        except queue.Empty:
            pass

        root.after(500, check_queue)

    check_queue()
    root.mainloop()


def show_camera_error_popup(message):
    popup_queue.put({"type": "show", "message": message})


def close_camera_error_popup():
    popup_queue.put({"type": "close"})


# ==============================
# FLASK APP
# ==============================
app = Flask(__name__)


class MemoryMode:
    cpu = cv2.USAGE_ALLOCATE_HOST_MEMORY
    gpu = cv2.USAGE_ALLOCATE_DEVICE_MEMORY
    shared = cv2.USAGE_ALLOCATE_SHARED_MEMORY


class CamBuffer(neoapi.BufferBase):
    def __init__(self, width, height, memtype):
        super().__init__()
        self.memtype = memtype
        if memtype == MemoryMode.cpu:
            self.cpu_mat = np.ndarray((height, width, 1), np.uint8)
            self.RegisterMemory(self.cpu_mat, width * height)
        else:
            self.gpu_mat = cv2.UMat(height, width, cv2.CV_8UC1)
            self.cpu_mat = self.gpu_mat.get()
            self.RegisterMemory(self.cpu_mat, width * height)

    def __del__(self):
        self.UnregisterMemory()


class CameraProcessor:
    def __init__(self, serialnumber, profile_size, model_weights):
        self._camera = neoapi.Cam()
        self._camera.Connect(serialnumber)
        self._camera.f.ExposureTime.Set(22000)
        self._camera.DisableChunk()

        self._pixelformat = self._camera.f.PixelFormat.Get()
        self._identifier = serialnumber
        self._video_writer = None
        self._frames = 0
        self._run = False
        self._buffers = []

        self._clip_duration = 2 * 60
        self.profile_size = profile_size
        self.model_weights = model_weights

        self._latest_frame = None
        self._frame_lock = threading.Lock()
        self.frame_queue = queue.Queue(maxsize=10)

        self._base_directory = "/data1/Bsp_Video_Analysis/video_storage/Dog_House_L2"

        self.camera_offline = False

        print(f"Camera Temperature: {self._camera.f.DeviceTemperature.Get()}°C")

    def Setup(self, memtype):
        cv2.ocl.setUseOpenCL(memtype != MemoryMode.cpu)
        self._SetupBuffers(3, memtype)
        self._camera.SetUserBufferMode()

    def Start(self):
        self._run = True
        threading.Thread(target=self._ProcessFrames, daemon=True).start()
        threading.Thread(target=self._ProcessDetection, daemon=True).start()

    def Stop(self):
        self._run = False

    def FreeCamBuffers(self):
        while self._buffers:
            self._camera.RevokeUserBuffer(self._buffers.pop())

    def _SetupBuffers(self, count, memtype):
        width = self._camera.f.Width.Get()
        height = self._camera.f.Height.Get()
        self.FreeCamBuffers()
        for _ in range(count):
            buf = CamBuffer(width, height, memtype)
            self._buffers.append(buf)
            self._camera.AddUserBuffer(buf)

    def _ProcessFrames(self):
        try:
            self._InitializeVideoWriter()
            first_frame_time = time.time()
            frame_count = 0
            max_frames_per_clip = 5400

            while self._run:
                try:
                    image = self._camera.GetImage()

                    if image.IsEmpty():
                        if not self.camera_offline:
                            show_camera_error_popup("DOG HOUSE L2: Camera disconnected.")
                            send_telegram_alert("🚨 <b>DOG HOUSE L2</b>\nCamera disconnected!")
                            self.camera_offline = True
                        time.sleep(0.5)
                        continue

                    if self.camera_offline:
                        close_camera_error_popup()
                        self.camera_offline = False

                    cambuf = image.GetUserBuffer()
                    img_mat = cambuf.cpu_mat

                    if self._pixelformat == neoapi.PixelFormat_BayerRG8:
                        img_mat = cv2.cvtColor(img_mat, cv2.COLOR_BayerRG2RGB)

                    frame = img_mat.copy()

                    if not self.frame_queue.full():
                        self.frame_queue.put(frame)

                    if self._video_writer:
                        self._video_writer.write(frame)
                        frame_count += 1

                    elapsed = time.time() - first_frame_time
                    if elapsed >= self._clip_duration or frame_count >= max_frames_per_clip:
                        self._video_writer.release()
                        self._InitializeVideoWriter()
                        first_frame_time = time.time()
                        frame_count = 0

                except neoapi.NeoException:
                    if not self.camera_offline:
                        show_camera_error_popup("DOG HOUSE L2: Camera disconnected.")
                        self.camera_offline = True

                    time.sleep(5)
                    try:
                        self._camera.Connect(self._identifier)
                        close_camera_error_popup()
                        self.camera_offline = False
                    except:
                        pass

        except Exception as e:
            print("Frame processing error:", e)

    def _ProcessDetection(self):
        while self._run:
            if not self.frame_queue.empty():
                frame = self.frame_queue.get()
                processed = detect_objects(frame, self.profile_size, self.model_weights)
                with self._frame_lock:
                    _, buf = cv2.imencode(".jpg", processed)
                    self._latest_frame = buf.tobytes()

    def get_latest_frame(self):
        with self._frame_lock:
            return self._latest_frame

    def _InitializeVideoWriter(self):
        now = datetime.now()
        folder = os.path.join(
            self._base_directory,
            str(now.year),
            now.strftime("%B"),
            f"{now.day:02d}",
            self.profile_size,
            f"{now.hour:02d}"
        )
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{now.strftime('%Y%m%d_%H%M%S')}.mp4")

        self._video_writer = cv2.VideoWriter(
            path,
            cv2.VideoWriter_fourcc(*"mp4v"),
            45,
            (self._camera.f.Width.Get(), self._camera.f.Height.Get()),
            True
        )


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--profile", required=True)
    p.add_argument("--model_weights", required=True)
    p.add_argument("--serial", required=True)
    return p.parse_args()


def FindDevices(args):
    devices = []
    for info in neoapi.CamInfoList_Get():
        if info.GetSerialNumber() == args.serial:
            devices.append(CameraProcessor(args.serial, args.profile, args.model_weights))
    return devices


def generate_frames(cam):
    while True:
        frame = cam.get_latest_frame()
        if frame:
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"


@app.route("/video_feed")
def video_feed():
    if not devices:
        return "No camera", 404
    return Response(generate_frames(devices[0]),
                    mimetype="multipart/x-mixed-replace; boundary=frame")


def main():
    args = parse_args()
    global devices
    devices = FindDevices(args)
    if not devices:
        sys.exit(1)

    threading.Thread(target=popup_dispatcher, daemon=True).start()

    for d in devices:
        d.Setup(MemoryMode.cpu)
        d.Start()

    print("Video Feed: http://localhost:8001/video_feed")
    serve(app, host="0.0.0.0", port=8001)


if __name__ == "__main__":
    main()
