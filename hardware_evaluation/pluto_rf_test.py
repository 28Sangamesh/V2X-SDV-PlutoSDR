#!/usr/bin/env python3
"""
Pluto → Pluto RF Loopback / Link Test
======================================
Stage: Pluto → Pluto RF Test  (project roadmap "Next")

Purpose
-------
Verify that two ADALM-PLUTO SDR devices can exchange a known
RF signal over the air.  When hardware is present the script
uses real GNU Radio IIO (fmcomms2) source/sink blocks.
When no hardware is detected it falls back to a NumPy-based
BPSK software simulation.

Hardware wiring
---------------
  Pluto #1  TX port  ─── RF cable / over-the-air ───  Pluto #2  RX port
  (URI: ip:192.168.2.1)                               (URI: ip:192.168.3.1)

Usage
-----
  python3 pluto_rf_test.py                           # auto-detect
  python3 pluto_rf_test.py --tx ip:192.168.2.1 --rx ip:192.168.3.1
  python3 pluto_rf_test.py --simulate                # force simulation
"""

import argparse
import csv
import json
import struct
import time
import zlib
from pathlib import Path

import numpy as np
from gnuradio import gr, blocks, digital
from gnuradio import iio as gr_iio

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────────────────────────────────────

PLUTO_TX_URI   = "usb:1.5.5"
PLUTO_RX_URI   = "usb:1.6.5"
CENTER_FREQ_HZ = 915_000_000
SAMPLE_RATE_HZ = 1_000_000
BUFFER_SIZE    = 32_768
TX_GAIN_DB     = -20
RX_GAIN_DB     = 40

TEST_MESSAGE = {
    "message_type": "CAM",
    "station_id":   "pluto_tx_1",
    "test_id":      "pluto_rf_loopback",
    "timestamp":    time.time(),
    "latitude":     15.3647,
    "longitude":    75.1240,
    "speed_mps":    13.8,
}

OUTPUT_DIR   = Path(__file__).resolve().parent
RESULTS_FILE = OUTPUT_DIR / "pluto_rf_test_results.csv"

# ──────────────────────────────────────────────────────────────────────────────
# FRAME HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def build_frame(message: dict) -> bytes:
    payload = json.dumps(message, separators=(",", ":")).encode("utf-8")
    return payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def validate_frame(frame: bytes):
    if len(frame) < 5:
        return False, None
    payload = frame[:-4]
    if struct.unpack(">I", frame[-4:])[0] != zlib.crc32(payload) & 0xFFFFFFFF:
        return False, None
    try:
        return True, json.loads(payload.decode("utf-8"))
    except Exception:
        return False, None


def bytes_to_bits(data: bytes) -> list:
    return [(b >> s) & 1 for b in data for s in range(7, -1, -1)]


def bits_to_bytes(bits: list) -> bytes:
    out = bytearray()
    for i in range(0, len(bits) - 7, 8):
        v = sum(int(bits[i + k]) << (7 - k) for k in range(8))
        out.append(v)
    return bytes(out)


def rep_encode(bits: list) -> list:
    return [b for b in bits for _ in range(3)]


def rep_decode(bits: list) -> list:
    return [1 if sum(bits[i:i+3]) >= 2 else 0
            for i in range(0, len(bits) - 2, 3)]

# ──────────────────────────────────────────────────────────────────────────────
# NUMPY BPSK SIMULATION  (no GNU Radio flowgraph — avoids latency issues)
# ──────────────────────────────────────────────────────────────────────────────

def bpsk_simulate(bits: list, noise_std: float, seed: int = 42) -> list:
    """Pure NumPy BPSK simulation: TX → AWGN → hard-decision RX."""
    rng  = np.random.default_rng(seed)
    syms = 1.0 - 2.0 * np.array(bits, dtype=float)   # 0→+1, 1→-1
    rx   = syms + rng.normal(0.0, noise_std, len(syms))
    return (rx < 0.0).astype(int).tolist()

# ──────────────────────────────────────────────────────────────────────────────
# HARDWARE DETECTION
# ──────────────────────────────────────────────────────────────────────────────

def detect_pluto(uri: str) -> bool:
    """Return True if the Pluto at *uri* is reachable (uses iio_info CLI)."""
    import subprocess
    try:
        result = subprocess.run(
            ["iio_info", "-u", uri],
            capture_output=True, timeout=10
        )
        return result.returncode == 0
    except Exception:
        return False

# ──────────────────────────────────────────────────────────────────────────────
# GNU RADIO – HARDWARE TX FLOWGRAPH
# ──────────────────────────────────────────────────────────────────────────────

class PlutoTxFlowgraph(gr.top_block):
    def __init__(self, bits: list, tx_uri: str):
        gr.top_block.__init__(self, "Pluto TX")
        c   = digital.constellation_bpsk()
        pad = (bits * (BUFFER_SIZE // max(len(bits), 1) + 2))[:BUFFER_SIZE]
        self.src  = blocks.vector_source_b([int(b) for b in pad], True)
        self.mod  = digital.chunks_to_symbols_bc(c.points(), 1)
        self.scl  = blocks.multiply_const_cc(0.9)
        # fmcomms2_sink_fc32(uri, ch_en, buffer_size, cyclic)
        self.sink = gr_iio.fmcomms2_sink_fc32(tx_uri, [True, False], BUFFER_SIZE, True)
        self.sink.set_frequency(CENTER_FREQ_HZ)
        self.sink.set_samplerate(SAMPLE_RATE_HZ)
        self.sink.set_bandwidth(SAMPLE_RATE_HZ)       # single-arg
        self.sink.set_attenuation(0, abs(TX_GAIN_DB)) # channel 0, positive dB
        self.connect(self.src, self.mod, self.scl, self.sink)


class PlutoRxFlowgraph(gr.top_block):
    def __init__(self, rx_uri: str, num_bits: int):
        gr.top_block.__init__(self, "Pluto RX")
        c     = digital.constellation_bpsk()
        self.src  = gr_iio.fmcomms2_source_fc32(rx_uri, [True, False], BUFFER_SIZE)
        self.src.set_frequency(CENTER_FREQ_HZ)
        self.src.set_samplerate(SAMPLE_RATE_HZ)
        self.src.set_gain_mode(0, "manual")           # no set_bandwidth on source
        self.src.set_gain(0, RX_GAIN_DB)
        self.dem  = digital.constellation_decoder_cb(c.base())
        self.head = blocks.head(gr.sizeof_char, num_bits)
        self.snk  = blocks.vector_sink_b()
        self.connect(self.src, self.dem, self.head, self.snk)

    def received_bits(self) -> list:
        return list(self.snk.data())

# ──────────────────────────────────────────────────────────────────────────────
# TEST RUNNERS
# ──────────────────────────────────────────────────────────────────────────────

def run_simulation_test(frame: bytes) -> list:
    print("\n[MODE] Software simulation (no Pluto hardware detected)")
    print("─" * 62)

    orig_bits  = bytes_to_bits(frame)
    coded_bits = rep_encode(orig_bits)
    noise_levels = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]
    results = []

    print(f"{'Noise':>7}  {'Uncoded BER':>12}  {'Coded BER':>10}  "
          f"{'Uncoded CRC':>12}  {'Coded CRC':>10}")
    print("─" * 62)

    for idx, noise in enumerate(noise_levels):
        # Uncoded
        rx_u    = bpsk_simulate(orig_bits, noise, seed=idx)
        errs_u  = sum(a != b for a, b in zip(orig_bits, rx_u))
        ber_u   = errs_u / len(orig_bits)
        ok_u, _ = validate_frame(bits_to_bytes(rx_u))

        # Coded
        rx_c_raw = bpsk_simulate(coded_bits, noise, seed=idx + 100)
        rx_c     = rep_decode(rx_c_raw)[:len(orig_bits)]
        errs_c   = sum(a != b for a, b in zip(orig_bits, rx_c))
        ber_c    = errs_c / len(orig_bits)
        ok_c, msg_c = validate_frame(bits_to_bytes(rx_c))

        print(f"{noise:7.2f}  {ber_u:12.6f}  {ber_c:10.6f}  "
              f"{'PASS' if ok_u else 'FAIL':>12}  {'PASS' if ok_c else 'FAIL':>10}")

        results.append({
            "mode":              "simulation",
            "noise_std":         noise,
            "uncoded_ber":       round(ber_u, 8),
            "coded_ber":         round(ber_c, 8),
            "uncoded_crc":       "PASS" if ok_u else "FAIL",
            "coded_crc":         "PASS" if ok_c else "FAIL",
            "recovered_message": json.dumps(msg_c) if ok_c else "",
        })
    return results


def run_hardware_test(frame: bytes, tx_uri: str, rx_uri: str) -> list:
    print(f"\n[MODE] Hardware RF test")
    print(f"  TX → {tx_uri}   |   RX ← {rx_uri}")
    print("─" * 62)

    orig_bits  = bytes_to_bits(frame)
    coded_bits = rep_encode(orig_bits)
    results    = []

    for label, tx_bits, is_coded in [
        ("Uncoded",           orig_bits,  False),
        ("3× Repetition",     coded_bits, True),
    ]:
        print(f"\n  Transmitting: {label} ({len(tx_bits)} bits) …")
        fg_tx = PlutoTxFlowgraph(tx_bits, tx_uri)
        fg_tx.start()
        time.sleep(1.2)
        fg_rx = PlutoRxFlowgraph(rx_uri, len(tx_bits) + 64)
        fg_rx.run()
        fg_tx.stop()
        fg_tx.wait()

        rx_raw = fg_rx.received_bits()
        rx_bits = rep_decode(rx_raw[:len(coded_bits)]) if is_coded \
            else rx_raw[:len(orig_bits)]
        rx_bits = rx_bits[:len(orig_bits)]
        if len(rx_bits) < len(orig_bits):
            rx_bits += [0] * (len(orig_bits) - len(rx_bits))

        errors = sum(a != b for a, b in zip(orig_bits, rx_bits))
        ber    = errors / len(orig_bits)
        ok, m  = validate_frame(bits_to_bytes(rx_bits))

        print(f"  BER: {ber:.6f}   CRC: {'PASS ✓' if ok else 'FAIL ✗'}")
        if ok:
            print(f"  Recovered: {json.dumps(m)}")

        results.append({
            "mode":              "hardware_rf",
            "encoding":          label,
            "tx_uri":            tx_uri,
            "rx_uri":            rx_uri,
            "bits_transmitted":  len(tx_bits),
            "ber":               round(ber, 8),
            "crc_valid":         "PASS" if ok else "FAIL",
            "recovered_message": json.dumps(m) if ok else "",
        })
    return results

# ──────────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Pluto → Pluto RF link test for the V2X SDV project")
    parser.add_argument("--tx",       default=PLUTO_TX_URI)
    parser.add_argument("--rx",       default=PLUTO_RX_URI)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()

    print("=" * 62)
    print("  V2X SDV Project — Pluto → Pluto RF Test")
    print("=" * 62)

    frame = build_frame(TEST_MESSAGE)
    print(f"\nTest message  : {json.dumps(TEST_MESSAGE, indent=2)}")
    print(f"Frame size    : {len(frame)} bytes  ({len(frame)*8} bits)")
    print(f"Encoded size  : {len(rep_encode(bytes_to_bits(frame)))} bits  (3× repetition)")

    use_hw = not args.simulate
    if use_hw:
        tx_ok = detect_pluto(args.tx)
        rx_ok = detect_pluto(args.rx)
        use_hw = tx_ok and rx_ok
        if not use_hw:
            print(f"\n  Pluto TX detected: {tx_ok}")
            print(f"  Pluto RX detected: {rx_ok}")
            print("  → Falling back to software simulation.")

    rows = run_hardware_test(frame, args.tx, args.rx) if use_hw \
        else run_simulation_test(frame)

    with open(RESULTS_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"\n✓  Results saved → {RESULTS_FILE}")
    print("=" * 62)
    print("Pluto → Pluto RF test COMPLETE")
    print("=" * 62)


if __name__ == "__main__":
    main()
