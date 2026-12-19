"""
v2x_rf_common.py
================
Shared helpers for the V2X SDR hardware evaluation scripts.

Provides:
  - Frame build / validate (CRC-32 protected JSON)
  - Bit conversion utilities
  - FEC: 3× repetition coding, Hamming(7,4)
  - NumPy BPSK simulation (correct, fast, no GR flowgraph latency)
  - Hardware detection (ADALM-PLUTO via libiio)
  - GNU Radio hardware TX/RX flowgraphs (fmcomms2 / Pluto)
"""

import json
import struct
import zlib
from pathlib import Path

import numpy as np
from gnuradio import gr, blocks, digital
from gnuradio import iio as gr_iio

# ──────────────────────────────────────────────────────────────────────────────
# SDR DEFAULTS  (override per-script as needed)
# ──────────────────────────────────────────────────────────────────────────────

PLUTO_TX_URI   = "usb:1.5.5"      # Pluto #1 — transmitter
PLUTO_RX_URI   = "usb:1.6.5"      # Pluto #2 — receiver
CENTER_FREQ_HZ = 915_000_000
SAMPLE_RATE_HZ = 1_000_000
BUFFER_SIZE    = 32_768

# ──────────────────────────────────────────────────────────────────────────────
# FRAME HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def build_frame(msg: dict) -> bytes:
    """JSON-encode *msg* and append a 4-byte big-endian CRC-32."""
    payload = json.dumps(msg, separators=(",", ":")).encode("utf-8")
    return payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def validate_frame(frame: bytes):
    """Return (ok: bool, message: dict | None)."""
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

# ──────────────────────────────────────────────────────────────────────────────
# FEC
# ──────────────────────────────────────────────────────────────────────────────

def rep_encode(bits: list) -> list:
    return [b for b in bits for _ in range(3)]


def rep_decode(bits: list) -> list:
    return [1 if sum(bits[i:i+3]) >= 2 else 0
            for i in range(0, len(bits) - 2, 3)]


# Hamming(7,4)
_G74 = np.array([
    [1,0,0,0, 1,0,1],
    [0,1,0,0, 1,1,0],
    [0,0,1,0, 1,1,1],
    [0,0,0,1, 0,1,1],
], dtype=np.uint8)

_H74 = np.array([
    [1,1,1,0, 1,0,0],
    [0,1,1,1, 0,1,0],
    [1,0,1,1, 0,0,1],
], dtype=np.uint8)


def hamming74_encode(bits: list) -> list:
    extra = (4 - len(bits) % 4) % 4
    b = bits + [0] * extra
    out = []
    for i in range(0, len(b), 4):
        nibble = np.array(b[i:i+4], dtype=np.uint8)
        out.extend((nibble @ _G74 % 2).tolist())
    return out


def hamming74_decode(bits: list) -> list:
    decoded = []
    for i in range(0, len(bits) - 6, 7):
        word = np.array(bits[i:i+7], dtype=np.uint8)
        s    = _H74 @ word % 2
        err  = int("".join(str(x) for x in s), 2) - 1
        if 0 <= err < 7:
            word[err] ^= 1
        decoded.extend(word[:4].tolist())
    return decoded

# ──────────────────────────────────────────────────────────────────────────────
# NUMPY BPSK SIMULATION
# ──────────────────────────────────────────────────────────────────────────────

def bpsk_simulate(bits: list, noise_std: float, seed: int = 42) -> list:
    """
    Pure-NumPy BPSK: TX → AWGN channel → hard-decision RX.

    Mapping: 0 → +1,  1 → -1
    """
    rng  = np.random.default_rng(seed)
    syms = 1.0 - 2.0 * np.array(bits, dtype=float)
    rx   = syms + rng.normal(0.0, noise_std, len(syms))
    return (rx < 0.0).astype(int).tolist()


def measure_ber(a: list, b: list) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 1.0
    return sum(x != y for x, y in zip(a[:n], b[:n])) / n

# ──────────────────────────────────────────────────────────────────────────────
# HARDWARE DETECTION
# ──────────────────────────────────────────────────────────────────────────────

def pluto_reachable(uri: str) -> bool:
    """Return True when the ADALM-PLUTO at *uri* responds via libiio."""
    import subprocess
    try:
        result = subprocess.run(
            ["iio_info", "-u", uri],
            capture_output=True, timeout=12
        )
        return result.returncode == 0
    except Exception:
        return False


def hardware_available(tx_uri: str = PLUTO_TX_URI,
                       rx_uri: str = PLUTO_RX_URI) -> tuple:
    """Return (use_hw: bool, tx_ok: bool, rx_ok: bool)."""
    tx_ok = pluto_reachable(tx_uri)
    rx_ok = pluto_reachable(rx_uri)
    return tx_ok and rx_ok, tx_ok, rx_ok

# ──────────────────────────────────────────────────────────────────────────────
# GNU RADIO HARDWARE FLOWGRAPHS
# ──────────────────────────────────────────────────────────────────────────────

class PlutoTxFg(gr.top_block):
    """
    BPSK transmitter using an ADALM-PLUTO (fmcomms2) sink.

    Verified API (GR IIO v0.23 / fmcomms2_sink_fc32):
      set_frequency(hz), set_samplerate(sps), set_bandwidth(bw),
      set_attenuation(chan, dB)   ← TX power control (0 = max power)

    *bits*         — list of 0/1 integers
    *uri*          — IIO URI  (e.g. "usb:1.5.5" or "ip:192.168.2.1")
    *attenuation*  — TX attenuation in dB (0 = full power, 89.75 = off)
    *center_hz*    — RF centre frequency (Hz)
    *sps*          — sample rate (samples/s)
    """

    def __init__(self, bits: list, uri: str,
                 attenuation: float = 20.0,
                 center_hz: int     = CENTER_FREQ_HZ,
                 sps: int           = SAMPLE_RATE_HZ):
        gr.top_block.__init__(self, "V2X TX")
        c   = digital.constellation_bpsk()
        pad = (bits * (BUFFER_SIZE // max(len(bits), 1) + 2))[:BUFFER_SIZE]

        self.src  = blocks.vector_source_b([int(b) for b in pad], True)
        self.mod  = digital.chunks_to_symbols_bc(c.points(), 1)
        self.scl  = blocks.multiply_const_cc(0.9)
        # cyclic=False → streaming mode (not one-shot playback)
        self.sink = gr_iio.fmcomms2_sink_fc32(uri, [True, False], BUFFER_SIZE, True)
        self.sink.set_frequency(center_hz)
        self.sink.set_samplerate(sps)
        self.sink.set_bandwidth(sps)              # single-arg API
        self.sink.set_attenuation(0, attenuation) # channel 0

        self.connect(self.src, self.mod, self.scl, self.sink)


class PlutoRxFg(gr.top_block):
    """
    BPSK receiver using an ADALM-PLUTO (fmcomms2) source.

    Verified API (GR IIO v0.23 / fmcomms2_source_fc32):
      set_frequency(hz), set_samplerate(sps),
      set_gain_mode(chan, mode), set_gain(chan, dB)

    *uri*       — IIO URI  (e.g. "usb:1.6.5")
    *num_bits*  — number of bits to collect before stopping
    *gain_db*   — manual RX gain in dB
    """

    def __init__(self, uri: str, num_bits: int,
                 gain_db: float  = 40.0,
                 center_hz: int  = CENTER_FREQ_HZ,
                 sps: int        = SAMPLE_RATE_HZ):
        gr.top_block.__init__(self, "V2X RX")
        c     = digital.constellation_bpsk()
        self.src  = gr_iio.fmcomms2_source_fc32(uri, [True, False], BUFFER_SIZE)
        self.src.set_frequency(center_hz)
        self.src.set_samplerate(sps)
        self.src.set_gain_mode(0, "manual")
        self.src.set_gain(0, gain_db)

        self.dem  = digital.constellation_decoder_cb(c.base())
        self.head = blocks.head(gr.sizeof_char, num_bits)
        self.snk  = blocks.vector_sink_b()
        self.connect(self.src, self.dem, self.head, self.snk)

    def received_bits(self) -> list:
        return list(self.snk.data())
