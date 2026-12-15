"""
Membuat video tiruan dari gambar parkir yang sudah ada.
Tujuan: menguji alur video -> YOLO -> API -> dashboard
sebelum ada rekaman asli / ESP32-CAM.

File ini TIDAK mengubah test_detection.py atau file lain.
"""

import os
import cv2

# ===== PENGATURAN =====
# Daftar gambar yang dipakai, urut sesuai urutan tampil.
# Boleh ditambah gambar lain (sebaiknya dengan sudut kamera yang mirip).
IMAGES = [
    "parking_images/parking_test2.jpg",
]

OUTPUT_PATH = "parking_videos/test_video.mp4"
WIDTH, HEIGHT = 1280, 720      # sama dengan ukuran acuan ROI
FPS = 10                       # frame per detik
SECONDS_PER_IMAGE = 5          # berapa detik tiap gambar ditampilkan
REPEAT = 6                     # daftar gambar diulang berapa kali

# ===== PROSES =====
os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

frames = []
for path in IMAGES:
    img = cv2.imread(path)
    if img is None:
        print(f"[LEWATI] Gambar tidak bisa dibaca: {path}")
        continue
    h, w = img.shape[:2]
    if (w, h) != (WIDTH, HEIGHT):
        print(f"[INFO] {path} berukuran {w}x{h}, diubah ke {WIDTH}x{HEIGHT}")
        img = cv2.resize(img, (WIDTH, HEIGHT))
    frames.append((path, img))

if not frames:
    raise SystemExit("Tidak ada gambar yang bisa dipakai. Periksa daftar IMAGES.")

writer = cv2.VideoWriter(
    OUTPUT_PATH,
    cv2.VideoWriter_fourcc(*"mp4v"),
    FPS,
    (WIDTH, HEIGHT),
)

total_frames = 0
for _ in range(REPEAT):
    for _, img in frames:
        for _ in range(FPS * SECONDS_PER_IMAGE):
            writer.write(img)
            total_frames += 1

writer.release()

print("\n===== VIDEO TIRUAN SELESAI =====")
print("Gambar dipakai :", [p for p, _ in frames])
print("Disimpan di    :", OUTPUT_PATH)
print(f"Ukuran         : {WIDTH} x {HEIGHT}")
print(f"Durasi         : {total_frames / FPS:.0f} detik")