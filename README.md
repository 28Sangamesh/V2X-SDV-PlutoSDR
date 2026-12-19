# V2X-Enabled Software-Defined Vehicle (SDV)

Senior Design Project implementing a V2V/V2X communication prototype with **ADALM-PLUTO SDR** hardware (direct `libiio` via Python `ctypes`), ETSI ITS-style **CAM/DENM** messaging, **CRC-32** integrity checking, **3× repetition coding**, **DAIR-V2X-Seq / MOSAIC-Barnim** trajectory replay, and a live **Streamlit + HTML5 Canvas** dashboard.

## Repository Structure

| Path | Description |
| --- | --- |
| `dashboard/app.py` | Streamlit dashboard with 2D bird's-eye vehicle simulation, live event log, risk bar chart, and decision summary |
| `hardware_evaluation/real_rf_bpsk.py` | Direct `libiio` (`ctypes`) dual-PlutoSDR BPSK TX→RX RF test script |
| `hardware_evaluation/real_rf_v2x_cam.py` | ETSI ITS CAM/DENM message transmission, CRC-32 validation, and latency logger |
| `hardware_evaluation/final_hardware_demo.py` | 20-frame V2X CAM demo with GPS/speed ramp and HTML report export |
| `hardware_evaluation/pluto_rf_test.py` | AWGN BER vs. noise sweep comparing uncoded vs. 3× repetition BPSK |
| `hardware_evaluation/gnuradio_v2x_link.py` | GNU Radio software link evaluation on MOSAIC critical event (`veh_1` → `veh_0`) |
| `hardware_evaluation/v2x_rf_common.py` | Shared framing, CRC-32, repetition coding, and BPSK helpers |
| `hardware_evaluation/dair_v2x_dataset.json` | 270-frame DAIR-V2X-Seq formatted MOSAIC-Barnim trace (`veh_25` → `veh_26`) |
| `mosaic_app/` | Eclipse MOSAIC Java CAM application source (`pom.xml`, `AdityaCamApp.java`) |
| `sumo/` | SUMO network, routes, config, and TraCI V2X bridge scripts |
| `task1_communication/` | Baseline CAM/DENM JSON generators and UDP sender/receiver |
| `sangya/` | Evaluation CSV/JSON outputs and HTML/Markdown reports (open `V2X_SDV_Project_Submission.html` in a browser) |
| `GNU_Radio_Evaluation_Summary.txt` | Summary of the GNU Radio AWGN link evaluation |
| `mosaic_v2x_ber_comparison.png` | BER comparison plot from MOSAIC/GNU Radio evaluation |
| `requirements.txt` | Python package dependencies for running the dashboard and scripts |

## Quick Start

### 1. Setup Python Environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Run the Dashboard

```bash
source venv/bin/activate
streamlit run dashboard/app.py --server.port 8501
```

Open `http://localhost:8501` in a browser.

### 3. Run SDR / Simulation Scripts

Verify connected ADALM-PLUTO SDRs (requires host `libiio` utilities):

```bash
iio_info -u usb:1.5.5   # TX Pluto (veh_25)
iio_info -u usb:1.6.5   # RX Pluto (veh_26)
```

Run tests:

```bash
cd hardware_evaluation
python3 real_rf_bpsk.py --tx usb:1.5.5 --rx usb:1.6.5   # Direct libiio hardware RF test
python3 real_rf_v2x_cam.py --simulate --count 15         # CAM/DENM framing & CRC validation
python3 final_hardware_demo.py --simulate --count 20     # 20-message V2X CAM demo
python3 pluto_rf_test.py                                 # BER vs. AWGN noise sweep
```

## Hardware Configuration (`real_rf_bpsk.py`)

- **SDRs:** 2× Analog Devices ADALM-PLUTO Rev.C (`Z7010-AD9364`), fw v0.21 (`usb:1.5.5` TX, `usb:1.6.5` RX)
- **Host Driver:** `libiio 0.23` called directly from Python via `ctypes` (bypasses GNU Radio `fmcomms2_sink_fc32` segfaults)
- **RF Parameters:** 915 MHz carrier, 1 Msps sample rate, 1 MHz bandwidth, BPSK (8 samples/bit), TX attenuation 20 dB, RX gain 40 dB, 4,096-sample IQ buffer

## Summary of Recorded Results

- **Hardware RF (`sangya/01_hardware_rf_bpsk_results.csv`):** Both Plutos pushed/received IQ buffers over `libiio` (1,304 uncoded bits, 3,912 coded bits). Measured BER ≈ 0.50 (expected over-the-air without carrier/timing synchronization or an SMA cable + 20–30 dB attenuator).
- **BER vs. Noise Sweep (Simulation, `sangya/04_ber_vs_noise_sweep.csv`):** At σ = 0.4, uncoded BPSK yielded BER = 0.008185 (CRC FAIL), while 3× repetition coding achieved BER = 0.000000 (CRC PASS).
- **GNU Radio Evaluation (`GNU_Radio_Evaluation_Summary.txt`):** At σ = 0.6, uncoded BPSK yielded BER = 0.016355 (REJECT), while 3× repetition coding achieved BER = 0.000000 (PASS).
- **CAM/DENM & Demo Suites (Simulation):** 15/15 CAM/DENM frames CRC PASS (avg latency 1.37 ms); 20/20 final demo CAM frames CRC PASS (avg latency 1.05 ms).
- **Dataset (`hardware_evaluation/dair_v2x_dataset.json`):** 270 sequential frames (`veh_25` → `veh_26`, Barnim, Germany), distance 0.00–5,473.76 m, SNR 13.56–88.33 dB, Doppler 0.00–110.16 Hz; decisions: 265 `CONTINUE`, 4 `SLOW_DOWN`, 1 `EMERGENCY_BRAKE`.

## Notes

- Large third-party runtime files (`mosaic/`), the nested upstream repository (`mosaic_source/`), Maven build outputs (`mosaic_app/target/`), virtual environments (`venv/`), and `.zip`/backup bundles are intentionally excluded via `.gitignore`.
- Hardware RF results and software simulation results are labeled separately in all CSV logs and HTML reports.
