import cv2

image_path = "parking_images/parking_test.jpg"

image = cv2.imread(image_path)

if image is None:
    print("Could not load image!")
    exit()

print("Image loaded.")
print("Click two opposite corners of each parking space.")
print("Press ESC when you are finished.")

points = []
parking_spaces = []


def mouse_callback(event, x, y, flags, param):
    global points

    if event == cv2.EVENT_LBUTTONDOWN:
        points.append((x, y))

        print(f"Point selected: ({x}, {y})")

        if len(points) == 2:
            x1, y1 = points[0]
            x2, y2 = points[1]

            parking_spaces.append((x1, y1, x2, y2))

            print(
                f"Parking space {len(parking_spaces)}: "
                f"({x1}, {y1}, {x2}, {y2})"
            )

            points = []


cv2.namedWindow("Parking Spaces")
cv2.setMouseCallback("Parking Spaces", mouse_callback)

while True:

    display = image.copy()

    for i, (x1, y1, x2, y2) in enumerate(parking_spaces):

        cv2.rectangle(
            display,
            (x1, y1),
            (x2, y2),
            (0, 255, 0),
            2
        )

        cv2.putText(
            display,
            f"P{i + 1}",
            (x1, y1 - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2
        )

    cv2.imshow("Parking Spaces", display)

    key = cv2.waitKey(1) & 0xFF

    if key == 27:
        break

cv2.destroyAllWindows()

print("\nFinal parking spaces:")

for i, space in enumerate(parking_spaces):
    print(f"P{i + 1} = {space}")
