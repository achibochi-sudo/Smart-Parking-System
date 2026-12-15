"""
Smart Parking - deteksi dari VIDEO / sumber kamera (berjalan terus).

Logika deteksi, ROI, perhitungan, dan format kiriman ke API
SAMA dengan test_detection.py. Yang berbeda hanya sumber gambarnya.

test_detection.py (versi gambar statis) TIDAK diubah dan tetap bisa dipakai.

Cara pakai:
  python3 detect_video.py                       -> sama seperti sebelumnya (Area B, test_video.mp4)
  python3 detect_video.py --area B --source parking_videos/test_video.mp4
  python3 detect_video.py --area B --no-roi     -> hitung semua motor tanpa ROI
  python3 detect_video.py --area B --no-window  -> tanpa jendela (dipakai saat dijalankan server)

Tekan tombol 'q' pada jendela video untuk berhenti.
"""

import argparse
import json
import os
import time
import urllib.request
import urllib.error

import cv2
import numpy as np
from ultralytics import YOLO

# Pindah ke folder script ini, supaya path model & video tetap benar
# walaupun script dijalankan dari folder lain (misalnya oleh server).
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# ===== PENGATURAN (nilai bawaan) =====
parser = argparse.ArgumentParser(description="Smart Parking - deteksi video")
parser.add_argument("--area", default="B", help="ID area, misalnya B")
parser.add_argument("--source", default="parking_videos/test_video.mp4",
                    help="File video atau alamat kamera")
parser.add_argument("--interval", type=int, default=60,
                    help="Deteksi + kirim ke website setiap ... detik")
parser.add_argument("--no-roi", action="store_true",
                    help="Hitung semua motor tanpa ROI")
parser.add_argument("--no-window", action="store_true",
                    help="Jangan tampilkan jendela video")
parser.add_argument("--samples", type=int, default=5,
                    help="Jumlah frame per deteksi; hasil akhirnya nilai tengah (median)")
parser.add_argument("--api", default="http://localhost:3000/api/iot/reading")
args = parser.parse_args()

AREA_ID = args.area.strip().upper()
VIDEO_SOURCE = args.source
INTERVAL_SECONDS = args.interval
USE_ROI = not args.no_roi
SHOW_WINDOW = not args.no_window
LOOP_VIDEO = True         # video diputar ulang terus agar sistem berjalan terus
api_url = args.api
SAMPLES = max(1, args.samples)

FRAME_WIDTH, FRAME_HEIGHT = 1280, 720   # ukuran acuan ROI
max_capacity = 30         # hanya untuk tampilan di jendela/Terminal; kapasitas resmi ada di server

# ROI - sama persis dengan test_detection.py
parking_areas = {
    "Area Tengah": [
        (0, 250), (1280, 250), (1280, 465), (0, 465)
    ],
    "Area Bawah": [
        (0, 485), (1280, 485), (1280, 720), (0, 720)
    ],
}
polygons = {
    name: np.array(coords, dtype="int32")
    for name, coords in parking_areas.items()
}

# ===== FUNGSI =====
def detect_and_count(model, frame):
    """Deteksi motor dan hitung per ROI (logika sama dengan test_detection.py)."""
    results = model(frame, device="cpu", conf=0.25, classes=[3], verbose=False)
    result = results[0]
    image = result.plot()

    if not USE_ROI:
        return image, {"Semua (tanpa ROI)": len(result.boxes)}, 0

    area_counts = {name: 0 for name in parking_areas}
    excluded_count = 0

    for box in result.boxes:
        x1, y1, x2, y2 = box.xyxy[0].tolist()
        point = (int((x1 + x2) / 2), int(y2))   # titik tengah-bawah kotak

        found_area = None
        for name, polygon in polygons.items():
            if cv2.pointPolygonTest(polygon, point, False) >= 0:
                found_area = name
                break

        if found_area is not None:
            area_counts[found_area] += 1
        else:
            excluded_count += 1

    # Gambar garis ROI
    for name, polygon in polygons.items():
        cv2.polylines(image, [polygon], True, (0, 255, 0), 3)
        x, y = parking_areas[name][0]
        cv2.putText(image, name, (x + 20, y + 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

    return image, area_counts, excluded_count


def parking_status(total_parked):
    available_slots = max(0, max_capacity - total_parked)
    if total_parked >= max_capacity:
        status = "PENUH"
    elif available_slots <= 5:
        status = "HAMPIR PENUH"
    else:
        status = "TERSEDIA"
    return available_slots, status


def send_to_api(total_parked):
    """Kirim ke Express dengan format yang sama seperti test_detection.py."""
    payload = {"areaId": AREA_ID, "occupied": total_parked, "source": "YOLO"}
    request = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            api_result = json.loads(response.read().decode("utf-8"))
            rec = api_result["record"]
            print(f"  -> Website: {rec['name']} | terisi {rec['occupied']} "
                  f"| tersedia {rec['available']} | {rec['status']}")
    except urllib.error.HTTPError as error:
        print("  -> Gagal mengirim data:", error.code, error.read().decode("utf-8"))
    except urllib.error.URLError as error:
        print("  -> Tidak dapat terhubung ke Express:", error.reason)


# ===== PROGRAM UTAMA =====
print("Memuat model YOLO...")
model = YOLO("yolo26s.pt")

cap = cv2.VideoCapture(VIDEO_SOURCE)
if not cap.isOpened():
    raise SystemExit(f"Video tidak bisa dibuka: {VIDEO_SOURCE}")

fps = cap.get(cv2.CAP_PROP_FPS) or 10
frame_delay = 1.0 / fps          # video diputar dengan kecepatan normal, seperti kamera
print(f"Area {AREA_ID} | Sumber: {VIDEO_SOURCE} | FPS {fps:.1f} | ROI: {'ON' if USE_ROI else 'OFF'}")
print(f"Deteksi dan kirim ke website setiap {INTERVAL_SECONDS} detik "
      f"(median dari {SAMPLES} frame).")
print("Tekan 'q' pada jendela video untuk berhenti.\n")

round_number = 0
next_detection = time.time()     # deteksi pertama langsung saat mulai
last_text = "Menunggu deteksi pertama..."

sampling = False                 # sedang mengumpulkan frame untuk satu deteksi
samples = []
frames_until_next_sample = 0
sample_start = 0.0
sample_gap = max(1, int(round(fps * 0.3)))   # jarak antar-frame sampel ~0,3 detik

while True:
    loop_start = time.time()
    ok, frame = cap.read()

    if not ok:
        if LOOP_VIDEO:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)   # putar ulang dari awal
            continue
        print("Video selesai.")
        break

    # Ukuran hanya disamakan ke 1280x720 jika memakai ROI (koordinat ROI
    # dibuat untuk ukuran itu). Tanpa ROI, gambar dibiarkan sesuai aslinya
    # agar video tegak/berbeda ukuran tidak menjadi gepeng.
    if USE_ROI and (frame.shape[1] != FRAME_WIDTH or frame.shape[0] != FRAME_HEIGHT):
        frame = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))

    # ===== DETEKSI DENGAN BEBERAPA FRAME (MEDIAN) =====
    # Satu frame saja bisa "berkedip" (motor kadang terdeteksi, kadang tidak).
    # Karena itu diambil beberapa frame berjarak ~0,3 detik, lalu dipakai
    # nilai tengahnya (median) supaya angka lebih stabil.
    if not sampling and time.time() >= next_detection:
        sampling = True
        samples = []
        frames_until_next_sample = 0
        sample_start = time.time()

    if sampling:
        if frames_until_next_sample == 0:
            image, area_counts, excluded_count = detect_and_count(model, frame)
            samples.append((sum(area_counts.values()), image, area_counts, excluded_count))
            frames_until_next_sample = sample_gap
        else:
            frames_until_next_sample -= 1

        if len(samples) >= SAMPLES:
            sampling = False
            round_number += 1
            next_detection = time.time() + INTERVAL_SECONDS

            ordered = sorted(samples, key=lambda item: item[0])
            total_parked, image, area_counts, excluded_count = ordered[len(ordered) // 2]
            all_counts = ",".join(str(item[0]) for item in samples)

            available_slots, status = parking_status(total_parked)
            elapsed = time.time() - sample_start

            detail = " | ".join(f"{n}: {c}" for n, c in area_counts.items())
            print(f"[#{round_number}] {time.strftime('%H:%M:%S')} | {detail} | "
                  f"total {total_parked} (median dari {all_counts}) | "
                  f"luar ROI {excluded_count} | {status} | {elapsed:.1f} s")

            send_to_api(total_parked)
            last_text = f"Total: {total_parked}/{max_capacity} - {status} ({time.strftime('%H:%M:%S')})"

            # Simpan gambar hasil deteksi terakhir (ditimpa setiap deteksi)
            # Tulis ke file sementara dulu, lalu ganti sekaligus, supaya website
            # tidak pernah membaca gambar yang baru setengah tersimpan.
            final_path = f"video_result_area_{AREA_ID}.jpg"
            temp_path = f"video_result_area_{AREA_ID}.tmp.jpg"
            cv2.imwrite(temp_path, image)
            os.replace(temp_path, final_path)

    if SHOW_WINDOW:
        view = frame.copy()
        if USE_ROI:
            for name, polygon in polygons.items():
                cv2.polylines(view, [polygon], True, (0, 255, 0), 2)
        cv2.putText(view, last_text, (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 3)
        cv2.imshow(f"Smart Parking - Area {AREA_ID}", view)
        wait_ms = max(1, int((frame_delay - (time.time() - loop_start)) * 1000))
        if (cv2.waitKey(wait_ms) & 0xFF) == ord("q"):
            print("Dihentikan oleh pengguna.")
            break
    else:
        time.sleep(max(0, frame_delay - (time.time() - loop_start)))

cap.release()
if SHOW_WINDOW:
    cv2.destroyAllWindows()
