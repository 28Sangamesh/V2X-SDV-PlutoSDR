import socket
import json
from datetime import datetime
from pathlib import Path


HOST = "0.0.0.0"
PORT = 5000

LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "v2x_messages.log"


def start_receiver():
    LOG_DIR.mkdir(exist_ok=True)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, PORT))

    print(f"UDP receiver listening on {HOST}:{PORT}")
    print("Waiting for V2X messages...")

    while True:
        data, address = sock.recvfrom(4096)

        received_time = datetime.now().isoformat(timespec="seconds")

        try:
            message = json.loads(data.decode("utf-8"))

            print(f"\nMessage received from {address}:")
            print(json.dumps(message, indent=4))

            log_entry = {
                "received_time": received_time,
                "sender": f"{address[0]}:{address[1]}",
                "message": message
            }

            with open(LOG_FILE, "a") as file:
                file.write(json.dumps(log_entry) + "\n")

        except json.JSONDecodeError:
            print("Received invalid JSON data")


if __name__ == "__main__":
    start_receiver()
