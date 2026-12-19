import os
import json
import time
import socket
import traci

PC2_IP = "127.0.0.1"
PORT = 5000

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

SUMO_CONFIG = os.path.join(
    os.path.dirname(__file__),
    "simulation.sumocfg"
)

traci.start([
    "sumo",
    "-c",
    SUMO_CONFIG
])

print("Connected to SUMO")
print(f"Sending CAM messages to {PC2_IP}:{PORT}\n")

for step in range(100):

    traci.simulationStep()

    vehicle_ids = traci.vehicle.getIDList()

    for vehicle_id in vehicle_ids:

        x, y = traci.vehicle.getPosition(vehicle_id)
        speed = traci.vehicle.getSpeed(vehicle_id)
        heading = traci.vehicle.getAngle(vehicle_id)

        cam = {
            "message_type": "CAM",
            "station_id": vehicle_id,
            "timestamp": time.time(),
            "position": {
                "x": round(x, 2),
                "y": round(y, 2)
            },
            "speed_mps": round(speed, 2),
            "heading_deg": round(heading, 2),
            "vehicle_type": "passenger_car"
        }

        data = json.dumps(cam).encode("utf-8")

        sock.sendto(data, (PC2_IP, PORT))

        print(
            f"Sent CAM from {vehicle_id} | "
            f"position=({x:.2f}, {y:.2f}) | "
            f"speed={speed:.2f} m/s"
        )

sock.close()
traci.close()

print("\nSUMO → V2X transmission completed.")
