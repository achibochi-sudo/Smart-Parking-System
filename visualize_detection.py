from ultralytics import YOLO
from pathlib import Path

model = YOLO("yolo11n.pt")

image_folder = Path("parking_images")

for image_path in image_folder.iterdir():

    if image_path.suffix.lower() not in [".jpg", ".jpeg", ".png"]:
        continue

    print(f"Processing {image_path.name}...")

    results = model(
        str(image_path),
        device="cpu",
        verbose=False
    )

    results[0].save(
        filename=f"runs/detect/{image_path.stem}_result.jpg"
    )

print("Finished!")
