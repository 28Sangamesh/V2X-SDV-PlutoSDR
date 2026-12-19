import json
import time


def generate_denm():
    return {
        "message_type": "DENM",
        "station_id": "vehicle_001",
        "timestamp": time.time(),
        "event": "ACCIDENT",
        "latitude": 15.3650,
        "longitude": 75.1250,
        "severity": "HIGH",
        "warning_radius_m": 200
    }


if __name__ == "__main__":
    denm_message = generate_denm()

    with open("messages/denm.json", "w") as file:
        json.dump(denm_message, file, indent=4)

    print("DENM generated and saved to messages/denm.json")
