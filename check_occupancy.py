from ultralytics import YOLO
import cv2

# Load YOLO model
model = YOLO("yolo11n.pt")

# Image
image_path = "parking_images/parking_test.jpg"

# Parking spaces
parking_spaces = {
    "P1": (230, 138, 246, 189),
    "P2": (311, 132, 343, 197),
    "P3": (376, 126, 410, 204),
    "P4": (434, 133, 488, 205),
    "P5": (504, 123, 550, 200),
}

# Run YOLO
results = model(
    image_path,
    device="cpu",
    conf=0.30,
    verbose=False
)

# Load image
image = cv2.imread(image_path)

# Check every parking space
for name, (x1, y1, x2, y2) in parking_spaces.items():

    occupied = False

    # Check detected objects
    for result in results:
        for box in result.boxes:

            class_id = int(box.cls[0])

            # YOLO class 3 = motorcycle
            if class_id != 3:
                continue

            bx1, by1, bx2, by2 = box.xyxy[0].tolist()

            # Center of motorcycle bounding box
            center_x = (bx1 + bx2) / 2
            center_y = (by1 + by2) / 2

            # Is motorcycle center inside parking space?
            if (
                x1 <= center_x <= x2
                and
                y1 <= center_y <= y2
            ):
                occupied = True

    # Draw result
    if occupied:
        label = f"{name}: OCCUPIED"
        color = (0, 0, 255)
    else:
        label = f"{name}: FREE"
        color = (0, 255, 0)

    cv2.rectangle(
        image,
        (x1, y1),
        (x2, y2),
        color,
        2
    )

    cv2.putText(
        image,
        label,
        (x1, y1 - 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        color,
        1
    )

    print(label)

# Save result
output_path = "runs/occupancy_result.jpg"

cv2.imwrite(output_path, image)

print()
print(f"Result saved to: {output_path}")
