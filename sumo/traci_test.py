import os
import sys
import traci

SUMO_BINARY = "sumo"

SUMO_CONFIG = os.path.join(
    os.path.dirname(__file__),
    "simulation.sumocfg"
)

traci.start([
    SUMO_BINARY,
    "-c",
    SUMO_CONFIG,
    "--start"
])

print("Connected to SUMO successfully!")

for step in range(20):
    traci.simulationStep()

    vehicle_ids = traci.vehicle.getIDList()

    print(f"\nSimulation step: {step}")
    print("Vehicles:", vehicle_ids)

    for vehicle_id in vehicle_ids:
        position = traci.vehicle.getPosition(vehicle_id)
        speed = traci.vehicle.getSpeed(vehicle_id)

        print(
            f"  {vehicle_id}: "
            f"position={position}, "
            f"speed={speed:.2f} m/s"
        )

traci.close()

print("\nTraCI test completed successfully.")
