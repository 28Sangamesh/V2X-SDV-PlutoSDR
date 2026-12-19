import os
import json
import time
import traci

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
print("Generating CAM messages...\n")

for step in range(20):

    traci.simulationStep()

    vehicle_ids = traci.vehicle.getIDList()

    for vehicle_id in vehicle_ids:

        x, y = traci.vehicle.getPosition(vehicle_id)
        speed = traci.vehicle.getSpeed(vehicle_id)
        angle = traci.vehicle.getAngle(vehicle_id)

        cam = {
            "message_type": "CAM",
            "station_id": vehicle_id,
            "timestamp": time.time(),
            "position": {
                "x": round(x, 2),
                "y": round(y, 2)
            },
            "speed_mps": round(speed, 2),
            "heading_deg": round(angle, 2),
            "vehicle_type": "passenger_car"
        }

        print(json.dumps(cam, indent=2))
        print("-" * 50)

traci.close()

print("SUMO simulation and CAM generation completed.")
