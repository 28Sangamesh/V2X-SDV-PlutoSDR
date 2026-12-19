import socket
import json
import sys
from pathlib import Path


HOST = "10.3.5.110"
PORT = 5000


def send_message(message_file):
    message_path = Path(message_file)

    if not message_path.exists():
        print(f"Error: {message_file} not found")
        sys.exit(1)

    with open(message_path, "r") as file:
        message = json.load(file)

    data = json.dumps(message).encode("utf-8")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.sendto(data, (HOST, PORT))
    sock.close()

    print(f"Sent {message['message_type']} to {HOST}:{PORT}")


if __name__ == "__main__":
    message_file = sys.argv[1] if len(sys.argv) > 1 else "messages/cam.json"
    send_message(message_file)
