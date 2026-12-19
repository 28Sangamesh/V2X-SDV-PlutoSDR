#!/usr/bin/env python3
"""
real_rf_bpsk.py  --  Direct libiio V2X RF Hardware Test
========================================================
Drives two ADALM-PLUTO SDRs directly via libiio ctypes
(bypasses GNU Radio which segfaults with this IIO version).

TX (usb:1.5.5): BPSK-modulates V2X CAM frames and transmits
RX (usb:1.6.5): captures samples and demodulates / decodes

Modes:
  1. Hardware RF  -- both Plutos detected and free
  2. Software sim -- pure-NumPy BPSK+AWGN fallback

Usage
-----
  python3 real_rf_bpsk.py                      # auto-detect
  python3 real_rf_bpsk.py --simulate            # force sim
  python3 real_rf_bpsk.py --tx usb:1.5.5 --rx usb:1.6.5
"""

import argparse
import csv
import ctypes
import json
import struct
import subprocess
import time
import zlib
from pathlib import Path

import numpy as np

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────────────────────────────────────

PLUTO_TX_URI   = "usb:1.5.5"
PLUTO_RX_URI   = "usb:1.6.5"
CENTER_FREQ_HZ = 915_000_000
SAMPLE_RATE_HZ = 1_000_000
BANDWIDTH_HZ   = 1_000_000
TX_ATTN_DB     = 20          # TX hardware-gain = -TX_ATTN_DB
RX_GAIN_DB     = 40          # RX manual gain in dB
BUFFER_SIZE    = 4096        # IQ samples per libiio buffer
SPB            = 8           # samples-per-bit (oversampling factor)
TX_REPETITIONS = 10          # how many buffer fills to send per test

TEST_MESSAGE = {
    "message_type": "CAM",
    "station_id":   "pluto_tx_1",
    "test_id":      "real_rf_bpsk",
    "timestamp":    time.time(),
    "latitude":     15.3647,
    "longitude":    75.1240,
    "speed_mps":    13.8,
}

OUTPUT_DIR   = Path(__file__).resolve().parent
RESULTS_FILE = OUTPUT_DIR / "v2x_sdr_results.csv"

# ──────────────────────────────────────────────────────────────────────────────
# FRAME / BIT HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def build_frame(msg: dict) -> bytes:
    payload = json.dumps(msg, separators=(",", ":")).encode()
    return payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def validate_frame(frame: bytes):
    if len(frame) < 5:
        return False, None
    payload = frame[:-4]
    if struct.unpack(">I", frame[-4:])[0] != zlib.crc32(payload) & 0xFFFFFFFF:
        return False, None
    try:
        return True, json.loads(payload.decode())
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


def measure_ber(a: list, b: list) -> float:
    n = min(len(a), len(b))
    return sum(x != y for x, y in zip(a[:n], b[:n])) / n if n else 1.0

# ──────────────────────────────────────────────────────────────────────────────
# BPSK MODULATION / DEMODULATION
# ──────────────────────────────────────────────────────────────────────────────

def bpsk_modulate(bits: list, spb: int = SPB) -> np.ndarray:
    """Return complex baseband IQ: 0->+1, 1->-1, oversampled by spb."""
    syms = np.array([1.0 - 2.0 * b for b in bits], dtype=complex)
    return np.repeat(syms, spb) * 0.85       # scale < 1 to avoid clipping


def bpsk_demodulate(iq: np.ndarray, num_bits: int, spb: int = SPB) -> list:
    """Hard-decision BPSK: average spb samples per symbol."""
    n = min(len(iq) // spb, num_bits)
    bits = []
    for i in range(n):
        avg = np.mean(iq[i*spb:(i+1)*spb].real)
        bits.append(0 if avg >= 0 else 1)
    return bits

# ──────────────────────────────────────────────────────────────────────────────
# HARDWARE DETECTION
# ──────────────────────────────────────────────────────────────────────────────

def pluto_reachable(uri: str, timeout: int = 10) -> bool:
    try:
        r = subprocess.run(["iio_info", "-u", uri],
                           capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False

# ──────────────────────────────────────────────────────────────────────────────
# DIRECT libiio WRAPPER
# ──────────────────────────────────────────────────────────────────────────────

def _load_libiio():
    lib = ctypes.CDLL("libiio.so.0")
    # context
    lib.iio_create_context_from_uri.restype  = ctypes.c_void_p
    lib.iio_create_context_from_uri.argtypes = [ctypes.c_char_p]
    lib.iio_context_destroy.argtypes         = [ctypes.c_void_p]
    # device / channel
    lib.iio_context_find_device.restype      = ctypes.c_void_p
    lib.iio_context_find_device.argtypes     = [ctypes.c_void_p, ctypes.c_char_p]
    lib.iio_device_find_channel.restype      = ctypes.c_void_p
    lib.iio_device_find_channel.argtypes     = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
    lib.iio_channel_enable.argtypes          = [ctypes.c_void_p]
    lib.iio_channel_attr_write.restype       = ctypes.c_ssize_t
    lib.iio_channel_attr_write.argtypes      = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    # buffer
    lib.iio_device_create_buffer.restype     = ctypes.c_void_p
    lib.iio_device_create_buffer.argtypes    = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_bool]
    lib.iio_buffer_destroy.argtypes          = [ctypes.c_void_p]
    lib.iio_buffer_push.restype              = ctypes.c_ssize_t
    lib.iio_buffer_push.argtypes             = [ctypes.c_void_p]
    lib.iio_buffer_refill.restype            = ctypes.c_ssize_t
    lib.iio_buffer_refill.argtypes           = [ctypes.c_void_p]
    lib.iio_buffer_start.restype             = ctypes.c_void_p
    lib.iio_buffer_start.argtypes            = [ctypes.c_void_p]
    lib.iio_buffer_end.restype               = ctypes.c_void_p
    lib.iio_buffer_end.argtypes              = [ctypes.c_void_p]
    lib.iio_buffer_step.restype              = ctypes.c_ssize_t
    lib.iio_buffer_step.argtypes             = [ctypes.c_void_p]
    return lib


class PlutoDevice:
    """
    Direct libiio accessor for one ADALM-PLUTO.
    is_tx=True  -> cf-ad9361-dds-core-lpc  (voltage0=I, voltage1=Q, output)
    is_tx=False -> cf-ad9361-lpc            (voltage0=I, voltage1=Q, input)
    """

    def __init__(self, uri: str, is_tx: bool):
        self._lib   = _load_libiio()
        self.is_tx  = is_tx
        self.ctx    = self._lib.iio_create_context_from_uri(uri.encode())
        if not self.ctx:
            raise RuntimeError(f"Cannot open IIO context: {uri}")

        self.phy = self._lib.iio_context_find_device(self.ctx, b"ad9361-phy")
        dev_name = b"cf-ad9361-dds-core-lpc" if is_tx else b"cf-ad9361-lpc"
        self.dev = self._lib.iio_context_find_device(self.ctx, dev_name)
        if not self.dev:
            raise RuntimeError(f"Device {dev_name!r} not found")
        self._buf = None

    # ── PHY configuration ──────────────────────────────────────────────────

    def _phy_write(self, ch_name: str, attr: str, value: str, out: bool):
        chan = self._lib.iio_device_find_channel(
            self.phy, ch_name.encode(), out)
        if chan:
            self._lib.iio_channel_attr_write(
                chan, attr.encode(), value.encode())

    def configure(self, freq_hz: int, srate_hz: int, bw_hz: int,
                  gain_or_atten: float):
        """Write RF parameters to the AD9361 PHY."""
        lo = "altvoltage1" if self.is_tx else "altvoltage0"
        self._phy_write(lo,         "frequency",         str(int(freq_hz)), True)
        self._phy_write("voltage0", "sampling_frequency", str(int(srate_hz)),
                        self.is_tx)
        self._phy_write("voltage0", "rf_bandwidth",       str(int(bw_hz)),
                        self.is_tx)
        if self.is_tx:
            self._phy_write("voltage0", "hardwaregain",
                            f"-{gain_or_atten:.1f}", True)
        else:
            self._phy_write("voltage0", "gain_control_mode", "manual", False)
            self._phy_write("voltage0", "hardwaregain",
                            f"{gain_or_atten:.1f}", False)
        time.sleep(0.3)   # let PLLs settle

    # ── Buffer management ──────────────────────────────────────────────────

    def _enable_channels(self):
        for name in (b"voltage0", b"voltage1"):
            ch = self._lib.iio_device_find_channel(self.dev, name, self.is_tx)
            if ch:
                self._lib.iio_channel_enable(ch)

    def open_buffer(self, n_samples: int = BUFFER_SIZE):
        self._enable_channels()
        self._buf = self._lib.iio_device_create_buffer(
            self.dev, n_samples, False)
        if not self._buf:
            raise RuntimeError("iio_device_create_buffer failed")
        self._n = n_samples
        start = self._lib.iio_buffer_start(self._buf)
        end   = self._lib.iio_buffer_end(self._buf)
        self._buf_size = end - start          # bytes in buffer

    def close_buffer(self):
        if self._buf:
            self._lib.iio_buffer_destroy(self._buf)
            self._buf = None

    # ── TX push ───────────────────────────────────────────────────────────

    def push_iq(self, iq: np.ndarray):
        """
        Write complex float array into the TX buffer and push it.
        IQ samples are interleaved int16 (I0 Q0 I1 Q1 ...).
        """
        scale = 2047.0
        i_s   = (iq.real * scale).clip(-2048, 2047).astype(np.int16)
        q_s   = (iq.imag * scale).clip(-2048, 2047).astype(np.int16)
        raw   = np.empty(len(iq) * 2, dtype=np.int16)
        raw[0::2] = i_s
        raw[1::2] = q_s

        start  = self._lib.iio_buffer_start(self._buf)
        nbytes = min(raw.nbytes, self._buf_size)
        ctypes.memmove(start, raw.ctypes.data, nbytes)
        self._lib.iio_buffer_push(self._buf)

    # ── RX refill ─────────────────────────────────────────────────────────

    def pull_iq(self) -> np.ndarray:
        """Refill the RX buffer and return complex float array."""
        self._lib.iio_buffer_refill(self._buf)
        start  = self._lib.iio_buffer_start(self._buf)
        n_i16  = self._buf_size // 2
        raw    = (ctypes.c_int16 * n_i16).from_address(start)
        arr    = np.frombuffer(raw, dtype=np.int16).copy().astype(float) / 2048.0
        return arr[0::2] + 1j * arr[1::2]

    def close(self):
        self.close_buffer()
        if self.ctx:
            self._lib.iio_context_destroy(self.ctx)
            self.ctx = None

# ──────────────────────────────────────────────────────────────────────────────
# HARDWARE RF TEST
# ──────────────────────────────────────────────────────────────────────────────

def run_hardware_test(frame: bytes, tx_uri: str, rx_uri: str) -> list:
    print(f"\n[MODE] Hardware RF test  (direct libiio, no GNU Radio)")
    print(f"  TX -> {tx_uri}   |   RX <- {rx_uri}")
    print("─" * 62)

    orig_bits  = bytes_to_bits(frame)
    coded_bits = rep_encode(orig_bits)
    results    = []

    tx = PlutoDevice(tx_uri, is_tx=True)
    rx = PlutoDevice(rx_uri, is_tx=False)

    tx.configure(CENTER_FREQ_HZ, SAMPLE_RATE_HZ, BANDWIDTH_HZ, TX_ATTN_DB)
    rx.configure(CENTER_FREQ_HZ, SAMPLE_RATE_HZ, BANDWIDTH_HZ, RX_GAIN_DB)

    for label, tx_bits, is_coded in [
        ("Uncoded",        orig_bits,  False),
        ("3x Repetition",  coded_bits, True),
    ]:
        print(f"\n  Transmitting: {label} ({len(tx_bits)} bits) ...")

        # Build IQ waveform (tile to fill >= BUFFER_SIZE samples)
        iq_base = bpsk_modulate(tx_bits)
        n_tile  = max(1, int(np.ceil(BUFFER_SIZE / len(iq_base))))
        iq_tiled = np.tile(iq_base, n_tile)[:BUFFER_SIZE]

        tx.open_buffer(BUFFER_SIZE)
        rx.open_buffer(BUFFER_SIZE)

        # Transmit multiple times so RX can lock on
        for _ in range(TX_REPETITIONS):
            tx.push_iq(iq_tiled)

        time.sleep(0.3)   # settle

        # Collect RX buffers
        n_needed = len(tx_bits) * SPB
        n_bufs   = max(2, int(np.ceil(n_needed / BUFFER_SIZE)) + 1)
        iq_parts = [rx.pull_iq() for _ in range(n_bufs)]
        iq_rx    = np.concatenate(iq_parts)[:n_needed + BUFFER_SIZE]

        rx_bits_raw = bpsk_demodulate(iq_rx, len(tx_bits))
        if is_coded:
            rx_bits = rep_decode(rx_bits_raw[:len(coded_bits)])[:len(orig_bits)]
        else:
            rx_bits = rx_bits_raw[:len(orig_bits)]

        if len(rx_bits) < len(orig_bits):
            rx_bits += [0] * (len(orig_bits) - len(rx_bits))

        errors = sum(a != b for a, b in zip(orig_bits, rx_bits))
        ber    = errors / len(orig_bits)
        ok, m  = validate_frame(bits_to_bytes(rx_bits))

        print(f"  BER: {ber:.6f}   CRC: {'PASS' if ok else 'FAIL'}")
        if ok:
            print(f"  Recovered: {json.dumps(m)}")

        tx.close_buffer()
        rx.close_buffer()

        results.append({
            "mode":              "hardware_rf_libiio",
            "encoding":          label,
            "tx_uri":            tx_uri,
            "rx_uri":            rx_uri,
            "bits_transmitted":  len(tx_bits),
            "ber":               round(ber, 8),
            "crc_valid":         "PASS" if ok else "FAIL",
            "recovered_message": json.dumps(m) if ok else "",
        })

    tx.close()
    rx.close()
    return results

# ──────────────────────────────────────────────────────────────────────────────
# SOFTWARE SIMULATION FALLBACK
# ──────────────────────────────────────────────────────────────────────────────

def bpsk_simulate(bits: list, noise_std: float, seed: int = 42) -> list:
    rng  = np.random.default_rng(seed)
    syms = 1.0 - 2.0 * np.array(bits, dtype=float)
    rx   = syms + rng.normal(0.0, noise_std, len(syms))
    return (rx < 0.0).astype(int).tolist()


def run_simulation_test(frame: bytes) -> list:
    orig_bits  = bytes_to_bits(frame)
    coded_bits = rep_encode(orig_bits)
    print("\n[MODE] Software simulation (no hardware detected)")
    print("─" * 62)
    print(f"{'Noise':>7}  {'Uncoded BER':>12}  {'Coded BER':>10}  "
          f"{'Uncoded CRC':>12}  {'Coded CRC':>10}")
    print("─" * 62)

    results = []
    for idx, noise in enumerate([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]):
        rx_u    = bpsk_simulate(orig_bits,  noise, seed=idx)
        ber_u   = measure_ber(orig_bits, rx_u)
        ok_u, _ = validate_frame(bits_to_bytes(rx_u))

        rx_c_raw = bpsk_simulate(coded_bits, noise, seed=idx+100)
        rx_c     = rep_decode(rx_c_raw)[:len(orig_bits)]
        ber_c    = measure_ber(orig_bits, rx_c)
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

# ──────────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Direct libiio V2X RF hardware test for ADALM-PLUTO")
    parser.add_argument("--tx",       default=PLUTO_TX_URI)
    parser.add_argument("--rx",       default=PLUTO_RX_URI)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()

    print("=" * 62)
    print("  V2X SDV Project -- Direct libiio RF Test (BPSK)")
    print("=" * 62)

    frame = build_frame(TEST_MESSAGE)
    print(f"\nFrame size    : {len(frame)} bytes  ({len(frame)*8} bits)")
    print(f"Encoded size  : "
          f"{len(rep_encode(bytes_to_bits(frame)))} bits  (3x repetition)")

    use_hw = not args.simulate
    if use_hw:
        print("\nDetecting hardware ...")
        tx_ok  = pluto_reachable(args.tx)
        rx_ok  = pluto_reachable(args.rx)
        use_hw = tx_ok and rx_ok
        print(f"  Pluto TX ({args.tx}): {'OK' if tx_ok else 'NOT FOUND'}")
        print(f"  Pluto RX ({args.rx}): {'OK' if rx_ok else 'NOT FOUND'}")
        if not use_hw:
            print("  -> Falling back to software simulation.")

    if use_hw:
        try:
            rows = run_hardware_test(frame, args.tx, args.rx)
        except Exception as e:
            print(f"\n  Hardware test failed: {e}")
            print("  -> Falling back to software simulation.")
            rows = run_simulation_test(frame)
    else:
        rows = run_simulation_test(frame)

    with open(RESULTS_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"\n  Results saved -> {RESULTS_FILE}")
    print("=" * 62)
    print("RF test COMPLETE")
    print("=" * 62)


if __name__ == "__main__":
    main()
