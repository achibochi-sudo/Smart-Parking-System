from ultralytics import YOLO
import cv2
import json
import urllib.request
import urllib.error

# 1. Load model
model = YOLO("yolo26s.pt")

image_path = "parking_images/parking_test2.jpg"
max_capacity = 30

# 2. Define the three parking areas (ROI)
# Coordinates are based on the 1280 x 720 test image.
parking_areas = {
    "Area Tengah": [
        (0, 250), (1280, 250), (1280, 465), (0, 465)
    ],
    "Area Bawah": [
        (0, 485), (1280, 485), (1280, 720), (0, 720)
    ],
}
# 3. Detect motorcycles
results = model(
    image_path,
    device="cpu",
    conf=0.25,
    classes=[3],
    verbose=False
)

result = results[0]
image = result.plot()

# 4. Count motorcycles whose bottom-center point
# falls inside one of the parking areas.
area_counts = {name: 0 for name in parking_areas}
excluded_count = 0

for box in result.boxes:
    x1, y1, x2, y2 = box.xyxy[0].tolist()

    # Bottom-center point of the detection box
    point = (
        int((x1 + x2) / 2),
        int(y2)
    )

    found_area = None

    for name, coordinates in parking_areas.items():
        polygon = __import__("numpy").array(
            coordinates, dtype="int32"
        )

        inside = cv2.pointPolygonTest(
            polygon, point, False
        )

        if inside >= 0:
            found_area = name
            break

    if found_area is not None:
        area_counts[found_area] += 1
    else:
        excluded_count += 1

# 5. Draw the ROI boundaries
for name, coordinates in parking_areas.items():
    polygon = __import__("numpy").array(
        coordinates, dtype="int32"
    )

    cv2.polylines(
        image, [polygon], True, (0, 255, 0), 3
    )

    x, y = coordinates[0]
    cv2.putText(
        image, name, (x + 20, y + 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8, (0, 255, 0), 2
    )

# 6. Calculate parking summary
total_parked = sum(area_counts.values())
available_slots = max(0, max_capacity - total_parked)

if total_parked >= max_capacity:
    status = "PENUH"
elif available_slots <= 5:
    status = "HAMPIR PENUH"
else:
    status = "TERSEDIA"

# 6A. Send YOLO results to Express API

api_url = "http://localhost:3000/api/iot/reading"

payload = {
    "areaId": "B",
    "occupied": total_parked,
    "source": "YOLO"
}

request = urllib.request.Request(
    api_url,
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST"
)

try:
    with urllib.request.urlopen(request, timeout=5) as response:
        api_result = json.loads(
            response.read().decode("utf-8")
        )

        print("\n===== DATA TERKIRIM KE WEBSITE =====")
        print("Status       : Berhasil")
        print("Area         :", api_result["record"]["name"])
        print("Kendaraan    :", api_result["record"]["occupied"])
        print("Slot tersedia:", api_result["record"]["available"])
        print("Status parkir:", api_result["record"]["status"])

except urllib.error.HTTPError as error:
    print("\nGagal mengirim data:", error.code)
    print(error.read().decode("utf-8"))

except urllib.error.URLError as error:
    print("\nTidak dapat terhubung ke Express:", error.reason)

# 7. Display the results
print("\n===== SIMULASI SMART PARKING =====")
for name, count in area_counts.items():
    print(f"{name:20}: {count} motor")

print("----------------------------------")
print(f"Total motor dihitung : {total_parked}")
print(f"Deteksi di luar ROI  : {excluded_count}")
print(f"Kapasitas maksimum   : {max_capacity}")
print(f"Estimasi slot kosong : {available_slots}")
print(f"Status parkir        : {status}")

# 8. Save annotated image
output_path = "parking_test2_roi_result.jpg"
cv2.imwrite(output_path, image)

print(f"\nGambar hasil ROI disimpan: {output_path}")
