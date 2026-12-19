import json
import time


def generate_cam():
    return {
        "message_type": "CAM",
        "station_id": "vehicle_001",
        "timestamp": time.time(),
        "latitude": 15.3647,
        "longitude": 75.1240,
        "speed_mps": 13.8,
        "heading_deg": 90.0,
        "vehicle_type": "passenger_car"
    }


if __name__ == "__main__":
    cam_message = generate_cam()

    with open("messages/cam.json", "w") as file:
        json.dump(cam_message, file, indent=4)

    print("CAM generated and saved to messages/cam.json")
