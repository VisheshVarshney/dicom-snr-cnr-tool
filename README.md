# DICOM SNR/CNR Analysis Tool (Spine MRI)

GUI tool to review DICOM images, draw ROIs for **L4–L5 disc** (signal) and **CSF at L4 level** (reference), and export **SNR/CNR** results to Excel.

## What this repo contains

This repository is intended to be **open-source friendly**:

- **Source**: `script.py`
- **Dependencies**: `requirements.txt`
- **No patient data** is included or expected to be committed.

If you build a Windows executable (optional), only the single `.exe` and the matching `build/` folder should be committed (see below).

## Install (Python)

Python 3.9+ recommended.

```bash
pip install -r requirements.txt
```

## Run

```bash
python script.py
```

Then:

- Click **Select Root Directory**
- Choose the folder that contains your study export
- Navigate images and draw ROIs:
  - **Disc ROI(s)** (red): you may draw multiple
  - **CSF ROI** (blue): one ROI, sized to match the most recent disc ROI
- Use **Export to Excel** to save results

## Expected input folder structure

The scanner/export layout is assumed to be:

```
<ROOT>/
  <YYYYMMDD>/
    <PATIENT_NAME>/
      <SCAN_FOLDER_1>/
        <DICOM_FILES...>
      <SCAN_FOLDER_2>/
        <DICOM_FILES...>
```

The tool scans **all** scan folders and includes anything that can be read as DICOM.

## Output

- Exports an `.xlsx` file via a save dialog (you choose the location).
- The export includes per-disc ROI metrics (SNR disc, SNR CSF, CNR disc-vs-CSF).

## Building a Windows `.exe` (optional)

If you want a single-file Windows GUI executable:

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --name DICOM_SNR_CNR_TOOL_SUBHARTI script.py
```

This typically creates:

- `dist/DICOM_SNR_CNR_TOOL_SUBHARTI.exe`
- `build/DICOM_SNR_CNR_TOOL_SUBHARTI/`

## Privacy / data policy

- Do **not** commit any DICOMs, exports, screenshots, or logs.
- This project’s `.gitignore` is configured to only allow the minimal open-source artifacts.

## License

MIT License. See `LICENSE`.
