#!/usr/bin/env python3
"""
Real RF V2X / CAM Transmission
================================
Stage: Real RF V2X/CAM  (project roadmap)

Transmit realistic CAM and DENM V2X messages over a real
BPSK RF link using two ADALM-PLUTO SDR units, with
autonomous safety decisions based on received data.

Usage
-----
  python3 real_rf_v2x_cam.py                       # auto-detect
  python3 real_rf_v2x_cam.py --simulate             # force simulation
  python3 real_rf_v2x_cam.py --tx ip:192.168.2.1 --rx ip:192.168.3.1
  python3 real_rf_v2x_cam.py --count 5             # send 5 messages
"""

import argparse
import csv
import json
import math
import time
from datetime import datetime
from pathlib import Path

from v2x_rf_common import (
    build_frame, validate_frame, bytes_to_bits, bits_to_bytes,
    rep_encode, rep_decode, bpsk_simulate, measure_ber,
    hardware_available, PlutoTxFg, PlutoRxFg,
    PLUTO_TX_URI, PLUTO_RX_URI,
)

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────────────────────────────────────

CRITICAL_DISTANCE_M = 50.0
WARNING_DISTANCE_M  = 100.0
SIM_NOISE           = 0.3
TX_GAIN_DB          = -20

OUTPUT_DIR   = Path(__file__).resolve().parent
RESULTS_FILE = OUTPUT_DIR / "real_rf_v2x_cam_results.csv"
LOG_FILE     = OUTPUT_DIR / "real_rf_v2x_cam.log"

# ──────────────────────────────────────────────────────────────────────────────
# V2X MESSAGE GENERATORS
# ──────────────────────────────────────────────────────────────────────────────

import random as _rnd

def generate_cam(vehicle_id: str, seq: int) -> dict:
    rng = _rnd.Random(seq)
    return {
        "message_type":     "CAM",
        "protocol_version": 2,
        "station_id":       vehicle_id,
        "sequence_number":  seq,
        "generation_time":  datetime.utcnow().isoformat() + "Z",
        "latitude":         15.3647 + rng.uniform(-0.001, 0.001),
        "longitude":        75.1240 + rng.uniform(-0.001, 0.001),
        "altitude_m":       420.0,
        "speed_mps":        rng.uniform(8.0, 20.0),
        "heading_deg":      rng.uniform(0.0, 360.0),
        "vehicle_type":     "passenger_car",
        "v2x_link":         "RF_BPSK_PLUTO",
    }


def generate_denm(vehicle_id: str, seq: int, event: str = "ACCIDENT") -> dict:
    rng = _rnd.Random(seq + 1000)
    return {
        "message_type":     "DENM",
        "protocol_version": 2,
        "station_id":       vehicle_id,
        "sequence_number":  seq,
        "generation_time":  datetime.utcnow().isoformat() + "Z",
        "event_type":       event,
        "latitude":         15.3650 + rng.uniform(-0.0005, 0.0005),
        "longitude":        75.1250 + rng.uniform(-0.0005, 0.0005),
        "severity":         "HIGH",
        "warning_radius_m": 200,
        "v2x_link":         "RF_BPSK_PLUTO",
    }

# ──────────────────────────────────────────────────────────────────────────────
# SAFETY DECISION ENGINE
# ──────────────────────────────────────────────────────────────────────────────

def safety_decision(msg: dict) -> tuple:
    if msg.get("message_type") == "DENM":
        return ("CRITICAL", "EMERGENCY_BRAKE") \
            if msg.get("severity") == "HIGH" \
            else ("WARNING", "SLOW_DOWN")
    # CAM — distance-based
    dlat = (msg.get("latitude",  15.3647) - 15.3647) * 111_320
    dlon = (msg.get("longitude", 75.1240) - 75.1240) * 111_320 * math.cos(math.radians(15.3647))
    dist = math.sqrt(dlat**2 + dlon**2)
    if dist <= CRITICAL_DISTANCE_M:
        return "CRITICAL", "EMERGENCY_BRAKE"
    elif dist <= WARNING_DISTANCE_M:
        return "WARNING", "SLOW_DOWN"
    return "NORMAL", "CONTINUE"

# ──────────────────────────────────────────────────────────────────────────────
# SINGLE MESSAGE CYCLE
# ──────────────────────────────────────────────────────────────────────────────

def transmit_message(msg: dict, use_hw: bool,
                     tx_uri: str, rx_uri: str, seq: int) -> dict:
    frame  = build_frame(msg)
    orig   = bytes_to_bits(frame)
    coded  = rep_encode(orig)
    t0     = time.time()

    if use_hw:
        fg_tx = PlutoTxFg(coded, tx_uri, gain_db=TX_GAIN_DB)
        fg_tx.start()
        time.sleep(1.2)
        fg_rx = PlutoRxFg(rx_uri, len(coded) + 64)
        fg_rx.run()
        fg_tx.stop(); fg_tx.wait()
        rx_raw = fg_rx.received_bits()
    else:
        rx_raw = bpsk_simulate(coded, SIM_NOISE, seed=42 + seq)

    rx_dec = rep_decode(rx_raw[:len(coded)])[:len(orig)]
    if len(rx_dec) < len(orig):
        rx_dec += [0] * (len(orig) - len(rx_dec))

    ok, rx_msg    = validate_frame(bits_to_bytes(rx_dec))
    ber           = measure_ber(orig, rx_dec)
    latency_ms    = (time.time() - t0) * 1000
    risk, decision = safety_decision(rx_msg) if ok else ("UNKNOWN", "HOLD")

    return {
        "seq":          seq,
        "timestamp":    datetime.utcnow().isoformat() + "Z",
        "mode":         "hardware_rf" if use_hw else "simulation",
        "msg_type":     msg.get("message_type"),
        "station_id":   msg.get("station_id"),
        "frame_bytes":  len(frame),
        "coded_bits":   len(coded),
        "ber":          round(ber, 8),
        "crc_valid":    "PASS" if ok else "FAIL",
        "risk_level":   risk,
        "decision":     decision,
        "latency_ms":   round(latency_ms, 2),
    }

# ──────────────────────────────────────────────────────────────────────────────
# LIVE DISPLAY
# ──────────────────────────────────────────────────────────────────────────────

_COL = {
    "EMERGENCY_BRAKE": "\033[91m",
    "SLOW_DOWN":        "\033[93m",
    "CONTINUE":         "\033[92m",
    "HOLD":             "\033[90m",
}
_RST = "\033[0m"


def print_result(r: dict):
    col = _COL.get(r["decision"], "")
    print(
        f"  [{r['seq']:03d}] {r['msg_type']:5s} | "
        f"BER={r['ber']:.5f} | CRC={r['crc_valid']:4s} | "
        f"Risk={r['risk_level']:9s} | "
        f"{col}→ {r['decision']:16s}{_RST} | "
        f"{r['latency_ms']:6.0f} ms"
    )

# ──────────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="Real RF V2X CAM transmission")
    ap.add_argument("--tx",       default=PLUTO_TX_URI)
    ap.add_argument("--rx",       default=PLUTO_RX_URI)
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--count",    type=int, default=10)
    args = ap.parse_args()

    use_hw = not args.simulate
    if use_hw:
        use_hw, tx_ok, rx_ok = hardware_available(args.tx, args.rx)
        if not use_hw:
            print(f"  TX reachable: {tx_ok}  |  RX reachable: {rx_ok}")
            print("  Falling back to software simulation.\n")

    print("=" * 72)
    print("  V2X SDV — Real RF V2X/CAM Transmission")
    print(f"  Mode: {'HARDWARE RF' if use_hw else 'SOFTWARE SIMULATION'}")
    print("=" * 72)

    rows = []
    for seq in range(args.count):
        msg    = generate_denm("vehicle_rf_tx", seq) if seq % 5 == 4 \
            else generate_cam("vehicle_rf_tx", seq)
        result = transmit_message(msg, use_hw, args.tx, args.rx, seq)
        rows.append(result)
        print_result(result)
        if use_hw:
            time.sleep(0.5)

    # Summary
    total   = len(rows)
    passed  = sum(1 for r in rows if r["crc_valid"] == "PASS")
    avg_ber = sum(r["ber"] for r in rows) / total
    decs    = {}
    for r in rows:
        decs[r["decision"]] = decs.get(r["decision"], 0) + 1

    print("\n" + "─" * 72)
    print(f"  Messages: {total}  |  CRC: {passed}/{total}  |  Avg BER: {avg_ber:.6f}")
    print(f"  Decisions: {decs}")
    print("─" * 72)

    with open(RESULTS_FILE, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    with open(LOG_FILE, "w") as f:
        json.dump(rows, f, indent=2)

    print(f"  Results → {RESULTS_FILE}")
    print("Real RF V2X/CAM transmission COMPLETE")


if __name__ == "__main__":
    main()
