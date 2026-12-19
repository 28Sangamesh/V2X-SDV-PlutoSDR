#!/usr/bin/env python3

import json
import random
import struct
import zlib
import csv
from pathlib import Path

from gnuradio import digital

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

OUTPUT_DIR = Path(__file__).resolve().parent
RESULTS_CSV = OUTPUT_DIR / "v2x_sdr_results.csv"

NOISE_LEVELS = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
RANDOM_SEED = 42

random.seed(RANDOM_SEED)

# Verify GNU Radio BPSK support
assert digital.constellation_bpsk() is not None

# --------------------------------------------------
# V2X SAFETY MESSAGE
# --------------------------------------------------

v2x_message = {
    "message_type": "CAM",
    "sender": "veh_1",
    "receiver": "veh_0",
    "distance_m": 35.62,
    "risk_level": "CRITICAL",
    "decision": "EMERGENCY_BRAKE"
}

payload = json.dumps(
    v2x_message,
    separators=(",", ":")
).encode("utf-8")

# Append CRC-32
crc = zlib.crc32(payload) & 0xFFFFFFFF
frame = payload + struct.pack(">I", crc)

print("=" * 60)
print("V2X SOFTWARE-DEFINED RADIO EVALUATION")
print("=" * 60)
print("GNU Radio BPSK constellation:", digital.constellation_bpsk())
print("Payload size:", len(payload), "bytes")
print("CRC-protected frame:", len(frame), "bytes")
print("Frame length:", len(frame) * 8, "bits")

# --------------------------------------------------
# BIT CONVERSION
# --------------------------------------------------

def bytes_to_bits(data):
    return [
        (byte >> bit) & 1
        for byte in data
        for bit in range(7, -1, -1)
    ]


def bits_to_bytes(bits):
    usable_length = (len(bits) // 8) * 8
    bits = bits[:usable_length]

    output = bytearray()

    for i in range(0, len(bits), 8):
        value = 0
        for bit in bits[i:i + 8]:
            value = (value << 1) | bit
        output.append(value)

    return bytes(output)


# --------------------------------------------------
# ERROR-CONTROL CODING
# --------------------------------------------------

def repetition_encode(bits):
    return [bit for bit in bits for _ in range(3)]


def repetition_decode(bits):
    decoded = []

    for i in range(0, len(bits) - 2, 3):
        group = bits[i:i + 3]
        decoded.append(1 if sum(group) >= 2 else 0)

    return decoded


# --------------------------------------------------
# BPSK MODULATION AND NOISY CHANNEL
# --------------------------------------------------

def transmit_bpsk(bits, noise_std):
    received_bits = []

    for bit in bits:
        # BPSK: bit 0 -> +1, bit 1 -> -1
        symbol = 1.0 if bit == 0 else -1.0

        # Simulated additive white Gaussian noise
        received_symbol = symbol + random.gauss(
            0.0, noise_std
        )

        # Coherent hard-decision demodulation
        recovered_bit = 0 if received_symbol >= 0 else 1

        received_bits.append(recovered_bit)

    return received_bits


# --------------------------------------------------
# FRAME VALIDATION
# --------------------------------------------------

def validate_frame(received_frame):
    if len(received_frame) < 4:
        return False, None

    received_payload = received_frame[:-4]
    received_crc = struct.unpack(
        ">I", received_frame[-4:]
    )[0]

    calculated_crc = zlib.crc32(
        received_payload
    ) & 0xFFFFFFFF

    if calculated_crc != received_crc:
        return False, None

    try:
        recovered_json = json.loads(
            received_payload.decode("utf-8")
        )
        return True, recovered_json
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, None


# --------------------------------------------------
# BER AND TRANSMISSION TESTS
# --------------------------------------------------

original_bits = bytes_to_bits(frame)
coded_bits = repetition_encode(original_bits)

print("\nNoise | Uncoded BER | Coded BER | Uncoded | Coded")
print("-" * 65)

results = []

for noise in NOISE_LEVELS:

    # Uncoded transmission
    uncoded_received = transmit_bpsk(
        original_bits, noise
    )

    uncoded_errors = sum(
        a != b
        for a, b in zip(original_bits, uncoded_received)
    )

    uncoded_ber = (
        uncoded_errors / len(original_bits)
    )

    uncoded_frame = bits_to_bytes(uncoded_received)
    uncoded_valid, _ = validate_frame(uncoded_frame)

    # Coded transmission
    coded_received = transmit_bpsk(
        coded_bits, noise
    )

    decoded_bits = repetition_decode(coded_received)

    coded_errors = sum(
        a != b
        for a, b in zip(original_bits, decoded_bits)
    )

    coded_ber = coded_errors / len(original_bits)

    coded_frame = bits_to_bytes(decoded_bits)
    coded_valid, recovered_json = validate_frame(coded_frame)

    print(
        f"{noise:4.1f} | "
        f"{uncoded_ber:11.6f} | "
        f"{coded_ber:9.6f} | "
        f"{'PASS' if uncoded_valid else 'REJECT':7} | "
        f"{'PASS' if coded_valid else 'REJECT'}"
    )

    results.append({
        "noise_std": noise,
        "uncoded_ber": uncoded_ber,
        "coded_ber": coded_ber,
        "uncoded_validation": "PASS" if uncoded_valid else "REJECT",
        "coded_validation": "PASS" if coded_valid else "REJECT",
        "coded_recovered_message": (
            json.dumps(recovered_json)
            if coded_valid else ""
        )
    })

# --------------------------------------------------
# SAVE RESULTS
# --------------------------------------------------

with open(RESULTS_CSV, "w", newline="") as file:
    writer = csv.DictWriter(
        file,
        fieldnames=results[0].keys()
    )
    writer.writeheader()
    writer.writerows(results)

print("\nResults saved to:", RESULTS_CSV)

print("\nImportant:")
print("- BPSK symbols and Gaussian noise were simulated in Python.")
print("- GNU Radio provides the verified BPSK constellation.")
print("- This script does not use GNU Radio flowgraph blocks.")
print("- No physical SDR or RF transmission is involved.")
