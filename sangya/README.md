# Sangya — V2X SDR Project Proof Folder
## Contents

| File | Description |
|------|-------------|
| `V2X_SDR_PROOF_REPORT.html` | **MAIN REPORT** — Open in browser, show to professor |
| `V2X_SDR_PROOF_REPORT.md` | Markdown version of the same report |
| `01_hardware_rf_bpsk_results.csv` | Real hardware TX→RX BPSK test via libiio |
| `02_v2x_cam_denm_results.csv` | ETSI ITS CAM + DENM message results (15/15 PASS) |
| `03_final_demo_results.csv` | Full hardware demo results (20/20 PASS) |
| `04_ber_vs_noise_sweep.csv` | BER vs AWGN noise level sweep |
| `05_v2x_transmission_log.json` | Full JSON log of all V2X transmissions |
| `06_dair_v2x_seq_dataset.json` | 270-frame DAIR-V2X-Seq dataset (Barnim GPS) |
| `07_hardware_demo_report.html` | Hardware demo HTML report from final_hardware_demo.py |
| `08_live_hardware_detection.json` | Live iio_info scan output |

## Quick Demo Command
```bash
# 1. Open proof report in browser
firefox /home/student/V2X_SDV_Project/sangya/V2X_SDR_PROOF_REPORT.html

# 2. Run live hardware test (plug Pluto SDRs first)
cd ~/V2X_SDV_Project/hardware_evaluation
python3 real_rf_bpsk.py --tx usb:1.5.5 --rx usb:1.6.5

# 3. Open dashboard
cd ~/V2X_SDV_Project && source venv/bin/activate
streamlit run dashboard/app.py --server.port 8506
# → http://localhost:8506
```
