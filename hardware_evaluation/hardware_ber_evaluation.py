#!/usr/bin/env python3
"""
Hardware BER Evaluation
========================
Stage: Hardware BER Evaluation  (project roadmap)

Comprehensive BER characterisation across:
  • TX output power / noise levels
  • FEC: Uncoded / 3× Repetition / Hamming(7,4)

Saves CSV results and a BER-vs-condition plot (PNG).

Usage
-----
  python3 hardware_ber_evaluation.py              # auto-detect
  python3 hardware_ber_evaluation.py --simulate   # force sim
  python3 hardware_ber_evaluation.py --tx ip:192.168.2.1 --rx ip:192.168.3.1
"""

import argparse
import csv
import json
import time
from pathlib import Path

from v2x_rf_common import (
    build_frame, validate_frame, bytes_to_bits, bits_to_bytes,
    rep_encode, rep_decode, bpsk_simulate, measure_ber,
    hamming74_encode, hamming74_decode,
    hardware_available, PlutoTxFg, PlutoRxFg,
    PLUTO_TX_URI, PLUTO_RX_URI,
)

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────────────────────────────────────

HW_TX_GAINS_DB   = [-40, -30, -20, -10, 0]
SIM_NOISE_LEVELS = [0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]
FRAMES_PER_POINT = 5

OUTPUT_DIR  = Path(__file__).resolve().parent
RESULTS_CSV = OUTPUT_DIR / "hardware_ber_evaluation.csv"
PLOT_FILE   = OUTPUT_DIR / "hardware_ber_evaluation.png"

TEST_MESSAGE = {
    "message_type": "CAM",
    "station_id":   "ber_eval_tx",
    "speed_mps":    13.8,
    "risk_level":   "CRITICAL",
    "decision":     "EMERGENCY_BRAKE",
}

# ──────────────────────────────────────────────────────────────────────────────
# BER MEASUREMENT
# ──────────────────────────────────────────────────────────────────────────────

def evaluate_point_sim(orig: list, schemes: dict,
                       noise: float, seed_base: int) -> list:
    rows = []
    for name, (tx_bits, dec_fn) in schemes.items():
        bers, crc_pass = [], 0
        for rep in range(FRAMES_PER_POINT):
            rx_raw   = bpsk_simulate(tx_bits, noise, seed=seed_base + rep * 7)
            rx_dec   = dec_fn(rx_raw)[:len(orig)]
            if len(rx_dec) < len(orig):
                rx_dec += [0] * (len(orig) - len(rx_dec))
            bers.append(measure_ber(orig, rx_dec))
            ok, _  = validate_frame(bits_to_bytes(rx_dec))
            if ok:
                crc_pass += 1
        avg_ber = sum(bers) / len(bers)
        rows.append({
            "condition":    f"noise={noise:.2f}σ",
            "fec_scheme":   name,
            "tx_bits":      len(tx_bits),
            "frames":       FRAMES_PER_POINT,
            "avg_ber":      round(avg_ber, 8),
            "crc_pass":     crc_pass,
            "crc_fail":     FRAMES_PER_POINT - crc_pass,
            "crc_pass_pct": round(100 * crc_pass / FRAMES_PER_POINT, 1),
        })
    return rows


def evaluate_point_hw(orig: list, schemes: dict,
                      tx_uri: str, rx_uri: str,
                      gain: float) -> list:
    rows = []
    for name, (tx_bits, dec_fn) in schemes.items():
        bers, crc_pass = [], 0
        for _ in range(FRAMES_PER_POINT):
            fg_tx = PlutoTxFg(tx_bits, tx_uri, gain_db=gain)
            fg_tx.start()
            time.sleep(1.0)
            fg_rx = PlutoRxFg(rx_uri, len(tx_bits) + 64)
            fg_rx.run()
            fg_tx.stop(); fg_tx.wait()
            rx_raw   = fg_rx.received_bits()
            rx_dec   = dec_fn(rx_raw)[:len(orig)]
            if len(rx_dec) < len(orig):
                rx_dec += [0] * (len(orig) - len(rx_dec))
            bers.append(measure_ber(orig, rx_dec))
            ok, _ = validate_frame(bits_to_bytes(rx_dec))
            if ok:
                crc_pass += 1
        avg_ber = sum(bers) / len(bers)
        rows.append({
            "condition":    f"TX_gain={gain:+.0f}dB",
            "fec_scheme":   name,
            "tx_bits":      len(tx_bits),
            "frames":       FRAMES_PER_POINT,
            "avg_ber":      round(avg_ber, 8),
            "crc_pass":     crc_pass,
            "crc_fail":     FRAMES_PER_POINT - crc_pass,
            "crc_pass_pct": round(100 * crc_pass / FRAMES_PER_POINT, 1),
        })
    return rows

# ──────────────────────────────────────────────────────────────────────────────
# PLOTTING
# ──────────────────────────────────────────────────────────────────────────────

def make_plot(all_rows: list, mode: str):
    if not HAS_MPL:
        print("  matplotlib not available — skipping plot")
        return

    schemes    = sorted(set(r["fec_scheme"] for r in all_rows))
    conditions = list(dict.fromkeys(r["condition"] for r in all_rows))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    for scheme in schemes:
        sub  = [r for r in all_rows if r["fec_scheme"] == scheme]
        sub.sort(key=lambda x: conditions.index(x["condition"]))
        bers = [max(r["avg_ber"], 1e-9) for r in sub]
        pcts = [r["crc_pass_pct"] for r in sub]
        ax1.semilogy(range(len(bers)), bers, marker="o", label=scheme)
        ax2.plot(range(len(pcts)), pcts, marker="s", label=scheme)

    for ax, ylabel, title in [
        (ax1, "BER (log)", f"BER vs Condition  ({mode})"),
        (ax2, "CRC pass %", f"CRC Pass Rate vs Condition  ({mode})"),
    ]:
        ax.set_title(title)
        ax.set_xlabel("Condition index")
        ax.set_ylabel(ylabel)
        ax.set_xticks(range(len(conditions)))
        ax.set_xticklabels(conditions, rotation=35, ha="right", fontsize=7)
        ax.legend()
        ax.grid(True, which="both", ls="--", alpha=0.5)

    ax1.set_ylim(bottom=1e-9)
    ax2.set_ylim(0, 105)
    plt.tight_layout()
    plt.savefig(str(PLOT_FILE), dpi=150)
    print(f"  Plot saved → {PLOT_FILE}")

# ──────────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="Hardware BER evaluation")
    ap.add_argument("--tx",       default=PLUTO_TX_URI)
    ap.add_argument("--rx",       default=PLUTO_RX_URI)
    ap.add_argument("--simulate", action="store_true")
    args = ap.parse_args()

    use_hw = not args.simulate
    if use_hw:
        use_hw, tx_ok, rx_ok = hardware_available(args.tx, args.rx)
        if not use_hw:
            print(f"  TX reachable: {tx_ok}  |  RX reachable: {rx_ok}")
            print("  Falling back to software simulation.\n")

    mode_str = "HARDWARE RF" if use_hw else "SOFTWARE SIMULATION"
    print("=" * 70)
    print(f"  Hardware BER Evaluation  —  {mode_str}")
    print("=" * 70)

    frame = build_frame(TEST_MESSAGE)
    orig  = bytes_to_bits(frame)
    ham   = hamming74_encode(orig)

    schemes = {
        "Uncoded":       (orig[:],        lambda b: b),
        "3x_Repetition": (rep_encode(orig), rep_decode),
        "Hamming(7,4)":  (ham,              hamming74_decode),
    }

    print(f"\n  Frame: {len(frame)} bytes  ({len(orig)} bits)")
    for name, (tb, _) in schemes.items():
        rate = len(orig) / len(tb)
        print(f"  {name:20s}: {len(tb)} bits  (rate {rate:.3f})")

    all_rows = []

    if use_hw:
        for idx, gain in enumerate(HW_TX_GAINS_DB):
            cond = f"TX_gain={gain:+.0f}dB"
            print(f"\n  [{idx+1}/{len(HW_TX_GAINS_DB)}] {cond}")
            rows = evaluate_point_hw(orig, schemes, args.tx, args.rx, gain)
            for r in rows:
                print(f"    {r['fec_scheme']:20s}  BER={r['avg_ber']:.6f}  "
                      f"CRC={r['crc_pass']}/{r['frames']}")
            all_rows.extend(rows)
    else:
        for idx, noise in enumerate(SIM_NOISE_LEVELS):
            cond = f"noise={noise:.2f}σ"
            print(f"\n  [{idx+1}/{len(SIM_NOISE_LEVELS)}] {cond}")
            rows = evaluate_point_sim(orig, schemes, noise, seed_base=idx * 100)
            for r in rows:
                print(f"    {r['fec_scheme']:20s}  BER={r['avg_ber']:.6f}  "
                      f"CRC={r['crc_pass']}/{r['frames']}")
            all_rows.extend(rows)

    with open(RESULTS_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=all_rows[0].keys())
        w.writeheader()
        w.writerows(all_rows)
    print(f"\n✓  Results → {RESULTS_CSV}")

    make_plot(all_rows, mode_str)

    print("\n" + "─" * 70)
    print(f"  {'FEC Scheme':20s}  {'Avg BER':>12}  {'CRC Pass %':>12}")
    print("  " + "─" * 48)
    for scheme in ["Uncoded", "3x_Repetition", "Hamming(7,4)"]:
        sub     = [r for r in all_rows if r["fec_scheme"] == scheme]
        avg_ber = sum(r["avg_ber"] for r in sub) / max(len(sub), 1)
        avg_crc = sum(r["crc_pass_pct"] for r in sub) / max(len(sub), 1)
        print(f"  {scheme:20s}  {avg_ber:>12.6f}  {avg_crc:>11.1f}%")
    print("─" * 70)
    print("Hardware BER Evaluation COMPLETE")


if __name__ == "__main__":
    main()
