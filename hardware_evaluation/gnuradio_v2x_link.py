#!/usr/bin/env python3

import csv
import json
import random
import struct
import zlib
from pathlib import Path

from gnuradio import gr, blocks, digital, channels

# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT_DIR = Path(__file__).resolve().parent
RESULTS_FILE = OUTPUT_DIR / "gnuradio_v2x_link_results.csv"

NOISE_LEVELS = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
RANDOM_SEED = 42

V2X_MESSAGE = {
    "message_type": "CAM",
    "sender": "veh_1",
    "receiver": "veh_0",
    "distance_m": 35.62,
    "risk_level": "CRITICAL",
    "decision": "EMERGENCY_BRAKE"
}


# ============================================================
# MESSAGE FRAMING
# ============================================================

def create_frame(message):
    payload = json.dumps(
        message, separators=(",", ":")
    ).encode("utf-8")

    crc = zlib.crc32(payload) & 0xFFFFFFFF
    frame = payload + struct.pack(">I", crc)

    return payload, frame


def bytes_to_bits(data):
    bits = []

    for byte in data:
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)

    return bits


def bits_to_bytes(bits):
    output = bytearray()

    for start in range(0, len(bits) - 7, 8):
        value = 0

        for bit in bits[start:start + 8]:
            value = (value << 1) | int(bit)

        output.append(value)

    return bytes(output)


def validate_frame(frame):
    if len(frame) < 4:
        return False, None

    payload = frame[:-4]
    received_crc = struct.unpack(">I", frame[-4:])[0]
    calculated_crc = zlib.crc32(payload) & 0xFFFFFFFF

    if received_crc != calculated_crc:
        return False, None

    try:
        message = json.loads(payload.decode("utf-8"))
        return True, message
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, None


# ============================================================
# REPETITION CODING
# ============================================================

def repetition_encode(bits):
    encoded = []

    for bit in bits:
        encoded.extend([int(bit)] * 3)

    return encoded


def repetition_decode(bits):
    decoded = []

    for start in range(0, len(bits) - 2, 3):
        group = bits[start:start + 3]
        decoded.append(1 if sum(group) >= 2 else 0)

    return decoded


# ============================================================
# GNU RADIO BPSK FLOWGRAPH
# One complex sample per symbol; no pulse shaping or timing
# recovery is required for this simplified simulation.
# ============================================================

class V2XFlowgraph(gr.top_block):

    def __init__(self, tx_bits, noise_std, seed):
        gr.top_block.__init__(self, "V2X BPSK Channel")

        source_data = [int(bit) for bit in tx_bits]

        self.source = blocks.vector_source_b(
            source_data, False
        )

        constellation = digital.constellation_bpsk()

        # Direct bit-to-symbol mapping.
        self.modulator = digital.chunks_to_symbols_bc(
            constellation.points(), 1
        )

        # Simulated additive white Gaussian noise channel.
        self.channel = channels.channel_model(
            float(noise_std),
            0.0,
            1.0,
            [1.0 + 0.0j],
            int(seed),
            False
        )

        self.demodulator = digital.constellation_decoder_cb(
            constellation.base()
        )

        self.sink = blocks.vector_sink_b()

        self.connect(self.source, self.modulator)
        self.connect(self.modulator, self.channel)
        self.connect(self.channel, self.demodulator)
        self.connect(self.demodulator, self.sink)

    def get_received_bits(self):
        return list(self.sink.data())


# ============================================================
# TRANSMISSION TEST
# ============================================================

def transmit_and_receive(original_bits, noise_std, seed, coded):
    if coded:
        tx_bits = repetition_encode(original_bits)
    else:
        tx_bits = list(original_bits)

    flowgraph = V2XFlowgraph(
        tx_bits,
        noise_std,
        seed
    )

    flowgraph.run()

    received = flowgraph.get_received_bits()

    # Align output length with the transmitted bit count.
    received = received[:len(tx_bits)]

    if coded:
        recovered_bits = repetition_decode(received)
    else:
        recovered_bits = received[:len(original_bits)]

    # Missing receiver output must not be counted as a success.
    if len(recovered_bits) < len(original_bits):
        missing = len(original_bits) - len(recovered_bits)
        recovered_bits.extend([None] * missing)

    recovered_bits = recovered_bits[:len(original_bits)]

    errors = sum(
        tx != rx
        for tx, rx in zip(original_bits, recovered_bits)
    )

    ber = errors / len(original_bits)

    if any(bit is None for bit in recovered_bits):
        return ber, False, None

    recovered_frame = bits_to_bytes(recovered_bits)
    valid, recovered_message = validate_frame(recovered_frame)

    return ber, valid, recovered_message


# ============================================================
# MAIN EVALUATION
# ============================================================

def main():
    payload, frame = create_frame(V2X_MESSAGE)
    original_bits = bytes_to_bits(frame)

    print("=" * 68)
    print("V2X GNU RADIO BPSK COMMUNICATION EVALUATION")
    print("=" * 68)
    print("Modulation: BPSK")
    print("Channel: simulated AWGN")
    print("Error control: 3-bit repetition coding")
    print("Validation: CRC-32 and JSON recovery")
    print()
    print("Payload size:", len(payload), "bytes")
    print("CRC-protected frame:", len(frame), "bytes")
    print("Uncoded frame length:", len(original_bits), "bits")
    print("Coded frame length:", len(original_bits) * 3, "bits")
    print()

    columns = [
        "noise_std",
        "uncoded_ber",
        "coded_ber",
        "uncoded_validation",
        "coded_validation",
        "recovered_message"
    ]

    results = []

    print(
        f"{'Noise':>7} | {'Uncoded BER':>12} | "
        f"{'Coded BER':>10} | {'Uncoded':>8} | {'Coded':>8}"
    )
    print("-" * 68)

    for index, noise in enumerate(NOISE_LEVELS):
        uncoded_ber, uncoded_valid, _ = transmit_and_receive(
            original_bits,
            noise,
            RANDOM_SEED + index,
            False
        )

        coded_ber, coded_valid, recovered_message = transmit_and_receive(
            original_bits,
            noise,
            RANDOM_SEED + index,
            True
        )

        print(
            f"{noise:7.2f} | {uncoded_ber:12.6f} | "
            f"{coded_ber:10.6f} | "
            f"{'PASS' if uncoded_valid else 'REJECT':>8} | "
            f"{'PASS' if coded_valid else 'REJECT':>8}"
        )

        results.append({
            "noise_std": noise,
            "uncoded_ber": uncoded_ber,
            "coded_ber": coded_ber,
            "uncoded_validation": (
                "PASS" if uncoded_valid else "REJECT"
            ),
            "coded_validation": (
                "PASS" if coded_valid else "REJECT"
            ),
            "recovered_message": (
                json.dumps(recovered_message)
                if coded_valid else ""
            )
        })

    with open(RESULTS_FILE, "w", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=columns
        )
        writer.writeheader()
        writer.writerows(results)

    print()
    print("Results saved to:", RESULTS_FILE)
    print()
    print("IMPORTANT:")
    print("- GNU Radio blocks perform BPSK mapping, channel and decoding.")
    print("- Repetition coding and CRC validation are implemented in Python.")
    print("- This is a software simulation, not physical RF transmission.")
    print("- Results depend on noise level and random seed.")


if __name__ == "__main__":
    main()

