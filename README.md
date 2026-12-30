<div align="center">

<img src="assets/icon.png" alt="" width="96" height="96">

# LeafArea & LAI Analyzer

**Measure leaf area and Leaf Area Index (LAI) from a photo or scan. Automatic, offline and auditable.**

[![Latest release](https://img.shields.io/github/v/release/ammarbinislamfahim/lai-app?label=release)](https://github.com/ammarbinislamfahim/lai-app/releases/latest)
[![Release build](https://github.com/ammarbinislamfahim/lai-app/actions/workflows/build.yml/badge.svg)](https://github.com/ammarbinislamfahim/lai-app/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20Linux%20%7C%20macOS-blue)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue)

[**Download**](https://github.com/ammarbinislamfahim/lai-app/releases/latest) ·
[Quick start](#quick-start) ·
[User guide](README_USER.md) ·
[Accuracy](#accuracy) ·
[API](#http-api) ·
[Report a problem](https://github.com/ammarbinislamfahim/lai-app/issues)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.webp">
  <img src="docs/images/results-light.webp" alt="The app after measuring a photo of four autumn leaves: each leaf is outlined, and a panel lists its area, length and width beside the total." width="100%">
</picture>

</div>

## Overview

Lay detached leaves on white paper beside a printed 2 cm calibration square, take a photo or a scan, and drop it into the app. It finds the square, works out the scale, outlines every leaf, and reports the one-sided area of each leaf and the total in cm². Enter the ground area and it also calculates LAI.

It replaces the manual ImageJ routine (*Set Scale → Color Threshold → Analyze Particles*) with one repeatable method, and it **tells you when a measurement is uncertain** instead of guessing silently. It is made for plant scientists, agronomists and students who need many leaves measured the same way.

### Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [How it works](#how-it-works)
- [Accuracy](#accuracy)
- [Limitations](#limitations)
- [Exported data](#exported-data)
- [Privacy and security](#privacy-and-security)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Release notes](#release-notes)
- [Contributing and support](#contributing-and-support)
- [Citation](#citation)
- [License and credits](#license-and-credits)

## Features

| Feature | What it does |
| :-- | :-- |
| **Automatic** | Finds the calibration square, sets the scale and outlines the leaves. There are no thresholds to adjust. |
| **Handles real leaves** | Green, yellow, red and brown leaves, shiny surfaces, insect holes, lobed and lace-like leaves. |
| **Corrects the photo** | Evens out lighting, ignores shadows, and straightens a mildly tilted photo. |
| **Batches** | Measures many photos together, with one total and one LAI value for the sample. |
| **Warns you** | Flags low resolution, weak contrast, touching leaves, leaves cut off by the edge, filled reflections and an unreliable scale. |
| **Auditable** | Exports to Excel and CSV with the scale, method, thresholds, confidence, warnings, software version and UTC time on every leaf row. |
| **Private** | Runs entirely on your computer. No account, no upload, no telemetry. |

## Quick start

> [!NOTE]
> This page describes **version 1.6.0, which is not released yet**. The current download is 1.5.6, which has the older interface and measuring method. To use 1.6.0 now, [run it from source](#run-from-source).

1. **Download** the file for your system from the [latest release](https://github.com/ammarbinislamfahim/lai-app/releases/latest) and [install it](#installation).
2. **Try it:** open the app and click **Measure this example**, or choose one of the sample photos.
3. **Measure your own leaves:** [print the calibration sheet](#1-print-the-calibration-sheet), take a photo, and drop it onto the window.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/start-dark.webp">
  <img src="docs/images/start-light.webp" alt="The start screen, with a button to choose photos and a tray of seven sample photos." width="100%">
</picture>

## Installation

| System | File | Notes |
| :-- | :-- | :-- |
| **Windows 10 / 11**, 64-bit | `LeafAreaAnalyzer-Setup-vX.Y.Z.exe` | Recommended. No administrator password needed. |
| Windows, portable | `LeafAreaAnalyzer-vX.Y.Z-portable.zip` | Unzip and run `LeafAreaAnalyzer.exe`. |
| **Linux**, x86_64 | `LeafAreaAnalyzer-vX.Y.Z-linux-x86_64.tar.gz` | Needs glibc 2.35 or newer (Ubuntu 22.04 or later, or similar). |
| **macOS**, Apple silicon | `LeafAreaAnalyzer-vX.Y.Z-macos.zip` | Best-effort build. On an Intel Mac, [run from source](#run-from-source). |

`X.Y.Z` stands for the version number.

> [!NOTE]
> The downloads are not code-signed, so Windows and macOS show a security warning the first time. The steps below explain how to continue. You can [verify your download](#verify-your-download) first.

<details>
<summary><b>Windows</b></summary>

1. Double-click `LeafAreaAnalyzer-Setup-vX.Y.Z.exe`.
2. If you see **"Windows protected your PC"**, click **More info**, then **Run anyway**.
3. Follow the installer. It installs for your user only, into `%LOCALAPPDATA%\Programs\LeafAreaAnalyzer`.
4. Leave **Open Leaf Area Analyzer when setup finishes** ticked, or start it later from the Start menu.

**Portable version:** right-click the `.zip`, choose **Extract All...**, open the `LeafAreaAnalyzer` folder and double-click `LeafAreaAnalyzer.exe`.

**Uninstall:** Settings → Apps → Installed apps.

</details>

<details>
<summary><b>Linux</b></summary>

```bash
tar -xzf LeafAreaAnalyzer-vX.Y.Z-linux-x86_64.tar.gz
./install_linux.sh
```

Do not use `sudo`. The app is copied to `~/.local/opt/LeafAreaAnalyzer` and added to your application menu as **Leaf Area & LAI Analyzer**. You can also start it from a terminal:

```bash
~/.local/opt/LeafAreaAnalyzer/LeafAreaAnalyzer
```

With Chrome, Chromium, Edge or Brave installed, the app opens in its own window. Otherwise it opens in your default browser.

**Uninstall:** `~/.local/opt/LeafAreaAnalyzer/uninstall_linux.sh`

</details>

<details>
<summary><b>macOS (Apple silicon)</b></summary>

1. Double-click `LeafAreaAnalyzer-vX.Y.Z-macos.zip` to unzip it.
2. In **Terminal**, go to the folder that contains `LeafAreaAnalyzer`. Remove the download quarantine flag, which causes the *"developer cannot be verified"* message, and start the app:

```bash
xattr -dr com.apple.quarantine LeafAreaAnalyzer
./LeafAreaAnalyzer/LeafAreaAnalyzer
```

</details>

#### Verify your download

Each release includes `SHA256SUMS.txt`. Compare it with the checksum of your file:

```powershell
# Windows (PowerShell)
Get-FileHash .\LeafAreaAnalyzer-Setup-vX.Y.Z.exe -Algorithm SHA256
```

```bash
# Linux, with SHA256SUMS.txt in the same folder
sha256sum -c SHA256SUMS.txt --ignore-missing

# macOS
shasum -a 256 LeafAreaAnalyzer-vX.Y.Z-macos.zip
```

## Usage

### 1. Print the calibration sheet

In the app, click **Calibration sheets** and download the **Blue 2.00 cm sheet**. Use the red sheet if your leaves are blue or dark purple. Print at **100 % / Actual size**, never "Fit to page".

Then **check the print with a ruler**. The square must measure 2.00 × 2.00 cm and the scale bar 10.0 cm. If the square came out as 1.96 cm, for example, enter `1.96` in the app. A 1 % error in the side length becomes a 2 % error in area.

### 2. Photograph or scan the leaves

| Do | Don't |
| :-- | :-- |
| Use plain, matte white paper | Use a coloured, patterned or glossy surface |
| Lay leaves flat and apart | Let leaves touch each other, the square or the photo edge |
| Shoot from straight above in soft, even light | Shoot at an angle, with flash or in hard shadow |
| Keep the original JPG, PNG or TIFF, at least 800 × 800 px | Send it through a messaging app, or use a screenshot |
| Use **one** calibration square per photo | Leave a second square in the frame |

A flatbed scanner at 300 dpi gives the best precision. Photos analyzed together may total up to 60 MB, a limit you can [change](#configuration).

### 3. Analyze, check and export

1. Drop one or more photos onto the window, or click **Choose photos**.
2. Check the side length and colour of the calibration square.
3. For LAI, choose how to give the ground area.
4. Click **Analyze photo**.
5. **Check the outlines.** Scroll to zoom, drag to move, and click a leaf for its values.
6. Click **Download Excel** or **Download CSV**.

### Leaf Area Index

> **LAI = total one-sided leaf area (m²) ÷ ground area (m²)**

| Mode | You enter | Use it when |
| :-- | :-- | :-- |
| **Leaf area only** | Nothing | You only need areas in cm² |
| **Ground area** | The ground area the leaves came from, in m² | You harvested a plot of known size |
| **Plants × area per plant** | Number of plants, and ground area per plant in m² | You harvested a known number of plants |

The result is only meaningful if the leaves you measured are **all** the leaves from that ground area.

## How it works

```mermaid
flowchart LR
    A[Photo or scan] --> B[Find square<br/>and set scale]
    B --> C[Correct tilt<br/>and lighting]
    C --> D[Separate leaf from<br/>paper and shadow]
    D --> E[Refine edges,<br/>check holes]
    E --> F[Measure<br/>each leaf]
    F --> G[Quality checks<br/>and export]
```

1. **Scale.** The square gives pixels per cm in two independent ways, from its area and from its edges. If they disagree, the app warns you.
2. **Lighting.** The brightness of the bare paper is estimated across the photo and evened out.
3. **Leaf or paper.** Each pixel is compared with the paper in the same photo, in CIELAB colour. A shadow dims red, green and blue by similar amounts, while leaf tissue changes the colour. That is how the two are told apart.
4. **Edges.** Each edge is placed halfway between the leaf tissue and the background right beside it, so pale margins and thin stalks keep their full width.
5. **Holes.** A gap counts as a hole if it shows paper and has a sharp rim. A white reflection fades in gradually, so it is filled in and reported.
6. **Area.** Leaf pixels are counted at full resolution: area = pixels ÷ (pixels per cm)². The reported uncertainty is half a pixel along the whole outline.

The same photo and settings always give the same result. There is no machine-learning model and no random step.

### Scale and confidence

| Scale from | Used when | Highest confidence |
| :-- | :-- | :-- |
| **Calibration square** | A blue or red square is found | High |
| **Image DPI** | No square, but the file records its resolution, as most scans do | Medium |
| **Set by hand** | Neither is available, and you mark a known length on the photo | Low |

Confidence drops further when a quality check raises a warning.

## Accuracy

Results on the 16 test scenes below differ from the reference area by **0.06 to 0.21 %**, and every leaf is counted correctly. The automated tests fail if the error exceeds 0.5 % at 50 px/cm or more, or 1 % below that.

The scenes use real leaves, scanned at 800 or 1200 dpi and placed digitally on white paper at a known scale. Reference areas were taken from the full-resolution scans with a separate method.

<details>
<summary><b>Results for every scene</b></summary>

<br>

| Scene | True scale (px/cm) | Measured scale (area) | Measured scale (edge) | Reference area (cm²) | Measured area (cm²) | Error | Leaves (true / found) | Extra squares excluded |
| :-- | --: | --: | --: | --: | --: | --: | :--: | :--: |
| `01_clean_standard` | 100.000 | 100.000 | 100.000 | 89.09 | 88.99 | -0.11% | 4 / 4 | 0 |
| `02_leaf_with_hole` | 100.000 | 100.000 | 100.000 | 76.91 | 76.77 | -0.17% | 1 / 1 | 0 |
| `03_mild_gaussian_noise` | 100.000 | 100.000 | 100.000 | 89.09 | 88.99 | -0.12% | 4 / 4 | 0 |
| `04_soft_gray_shadow` | 100.000 | 100.000 | 100.000 | 89.09 | 88.90 | -0.21% | 4 / 4 | 0 |
| `05_brightness_gradient` | 100.000 | 100.000 | 100.000 | 89.09 | 88.98 | -0.12% | 4 / 4 | 0 |
| `06_rotated_image` | 100.000 | 100.000 | 99.922 | 89.09 | 88.99 | -0.11% | 4 / 4 | 0 |
| `07_dust_specks` | 100.000 | 100.000 | 100.000 | 89.09 | 88.99 | -0.11% | 4 / 4 | 0 |
| `08_yellow_brown_leaves` | 100.000 | 100.000 | 100.000 | 68.70 | 68.62 | -0.12% | 3 / 3 | 0 |
| `09_border_and_red_calib` | 100.000 | 100.000 | 100.000 | 21.32 | 21.29 | -0.10% | 1 / 1 | 0 |
| `10_extra_calib_square` | 100.000 | 100.000 | 100.000 | 98.50 | 98.45 | -0.06% | 1 / 1 | 1 |
| `11_red_leaf` | 100.000 | 100.000 | 100.000 | 15.85 | 15.84 | -0.07% | 1 / 1 | 0 |
| `12_sheet_59_1_px_per_cm` | 59.100 | 59.100 | 59.051 | 98.50 | 98.43 | -0.07% | 1 / 1 | 1 |
| `large_A` (one large leaf) | 100.000 | 100.000 | 100.000 | 98.50 | 98.45 | -0.06% | 1 / 1 | 0 |
| `large_B` (three leaves, 5 to 11 cm wide) | 100.000 | 100.000 | 100.000 | 137.86 | 137.77 | -0.07% | 3 / 3 | 0 |
| `large_C` (one very large, spiky leaf with holes) | 100.000 | 100.000 | 100.000 | 99.51 | 99.35 | -0.16% | 1 / 1 | 0 |
| `large_D` (case B with a cast shadow and uneven light) | 100.000 | 100.000 | 100.000 | 137.86 | 137.70 | -0.12% | 3 / 3 | 0 |

</details>

> [!IMPORTANT]
> These scenes show how well the software measures a flat leaf on clean paper. They do **not** include printing errors, lens distortion, or curled and overlapping leaves. **Before publishing results, compare the app with ImageJ on your own scans.** The [validation guide](validation/validation_guide.md) explains how, and `validation/compare.py` calculates the differences. Replace the example rows in `validation_template.csv` with your own measurements first.

## Limitations

- **Flat, detached leaves only.** The app cannot estimate the LAI of a standing canopy from a photo.
- **Hidden area is not measured.** Where leaves overlap or curl, the covered part is missing.
- **Leaves that touch or share a stalk count as one object.** The app warns about most of them. The total area is unaffected, but the leaf count and per-leaf values are.
- **Stalks are included** in the area. Cut them off if you need the blade only.
- **A pure white reflection that reaches the leaf edge** cannot be told from paper and is left out.
- **Lace-like (skeleton) leaves are measured by their outline**, so the gaps between veins count as leaf. The app says when it does this.
- **Leaves cut off by the photo edge** are left out of the total, with a warning.

## Exported data

The Excel file has two sheets, and the CSV has the same two tables one after the other.

| Table | One row per | Main columns |
| :-- | :-- | :-- |
| `Per_Leaf_Data` | Leaf, then a `TOTAL` row | `Filename`, `Leaf_Number`, `Area_cm2`, `Area_px`, `Length_cm`, `Width_cm`, `Perimeter_cm`, `Solidity`, `Possible_Touching` |
| `Sample_Summary` | Photo, then the whole sample | `Leaf_Count`, `Total_Leaf_Area_cm2`, `Uncertainty_pm_cm2`, `Mean_Leaf_Area_cm2`, `Std_Leaf_Area_cm2`, `Ground_Area_m2`, `LAI_Mode`, `Sample_LAI` |

Both also record `Scale_px_per_cm`, `Scale_Area_px_per_cm`, `Scale_Edge_px_per_cm`, `Calibration_Method`, `Color_Threshold`, `Edge_Threshold`, `Confidence`, `Warnings`, `Software_Version` and `Date_Time_UTC`, so each number can be traced back to how it was made.

## Privacy and security

- **Your images stay on your computer.** The app sends nothing to the internet and has no telemetry.
- **It is not reachable from your network.** The local server listens on `127.0.0.1` only.
- **It stops by itself** a few seconds after you close the window.
- **Logs and settings** are kept in your user folder, never in the install folder:

| System | Folder |
| :-- | :-- |
| Windows | `%LOCALAPPDATA%\LeafAreaAnalyzer` |
| Linux | `~/.local/share/LeafAreaAnalyzer` |
| macOS | `~/Library/Application Support/LeafAreaAnalyzer` |

## Troubleshooting

| Problem | What to do |
| :-- | :-- |
| Windows or macOS blocks the app | See [Installation](#installation) for your system. |
| Calibration square not found | Show the whole square, away from leaves and edges, and check that the colour setting matches your sheet. Or set the scale by hand. |
| Image rejected | Use a JPG, PNG or TIFF of at least 800 × 800 px. If the photos total more than 60 MB, analyze fewer at a time. |
| Areas look too large or small | Measure the printed square with a ruler and enter its real side length. |
| Two leaves measured as one | Move them apart and take the photo again. |
| Part of a leaf is missing | Look for strong reflections. Use softer light, or a scanner. |
| Nothing opens on Linux | Start it from a terminal to see the message. If a library is missing: `sudo apt install libgl1 libglib2.0-0`. |

Still stuck? Open the log at `logs/app.log` in the [folder above](#privacy-and-security), and [open an issue](https://github.com/ammarbinislamfahim/lai-app/issues). Read the log before you attach it, because it may contain file names and folder paths.

## Development

### Run from source

Use Python **3.11**, the version the pinned dependencies are tested with. If your system has another version, install 3.11 beside it with [uv](https://docs.astral.sh/uv/) or [pyenv](https://github.com/pyenv/pyenv).

<details open>
<summary><b>Linux / macOS</b></summary>

```bash
# Linux only: system packages (Debian / Ubuntu / Kali)
sudo apt update
sudo apt install -y git libgl1 libglib2.0-0

# 1. Get the code
git clone https://github.com/ammarbinislamfahim/lai-app.git
cd lai-app

# 2. Create and activate a virtual environment
python3.11 -m venv .venv
source .venv/bin/activate

# 3. Install the pinned dependencies
pip install --upgrade pip
pip install -r requirements-lock.txt

# 4. Start the app
python launcher.py
```
</details>

<details>
<summary><b>Windows (PowerShell)</b></summary>

```powershell
# 1. Get the code (needs Git and Python 3.11, with "Add Python to PATH" ticked)
git clone https://github.com/ammarbinislamfahim/lai-app.git
cd lai-app

# 2. Create and activate a virtual environment
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install the pinned dependencies
python -m pip install --upgrade pip
pip install -r requirements-lock.txt

# 4. Start the app
python launcher.py
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` first, or use Command Prompt (`.venv\Scripts\activate.bat`).
</details>

### HTTP API

The interface uses a small local API that scripts can call too. Start the server on its own:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Measure a photo, then download the results with the `session_id` from the reply:

```bash
curl -F "files=@leaves.jpg" -F "calibration_color=blue" -F "ground_area_m2=0.25" http://127.0.0.1:8000/api/analyze
curl -OJ "http://127.0.0.1:8000/api/export/SESSION_ID?format=xlsx"
```

| Endpoint | Purpose |
| :-- | :-- |
| `POST /api/analyze` | Measure one or more images |
| `GET /api/export/{session_id}?format=csv` or `xlsx` | Download the results. They are kept only while the server runs. |
| `GET /api/calibration-sheet/{color}` | Calibration sheet as PDF, `blue` or `red` |
| `GET /api/health` | Status and version |

<details>
<summary><b>Parameters of <code>/api/analyze</code></b></summary>

<br>

| Form field | Default | Meaning |
| :-- | :-- | :-- |
| `files` | required | One or more JPG, PNG or TIFF files |
| `calibration_side_cm` | `2.0` | Measured side of the printed square |
| `calibration_color` | `blue` | `blue` or `red` |
| `manual_px_per_cm` | none | Scale to use instead of the square |
| `ground_area_m2` | none | Ground area, for LAI |
| `num_plants`, `area_per_plant_m2` | none | Alternative to `ground_area_m2` |

The full schema is at `/openapi.json` while the server is running.

</details>

### Configuration

| Environment variable | Purpose |
| :-- | :-- |
| `LEAFAREA_PORT` | Preferred local port (default 8000) |
| `LEAFAREA_BROWSER` | Browser to open, as a path or name |
| `LEAFAREA_NO_BROWSER=1` | Do not open a browser |
| `LEAFAREA_USER_DATA_DIR` | Folder for logs and settings |
| `LEAFAREA_MAX_UPLOAD_MB` | Limit in MB for the photos analyzed together (default 60) |

### Tests

```bash
pytest --ignore=tests/test_packaged.py
```

The suite covers accuracy, difficult light, calibration, the API and the launcher. `tests/test_packaged.py` checks a finished build, so run it after building.

### Build and release

`./build_linux.sh` tests and packages the Linux version. Pushing a tag such as `v1.2.3` starts the [release workflow](.github/workflows/build.yml), which tests, builds and publishes the Windows, Linux and macOS packages. Follow the [release checklist](RELEASE_CHECKLIST.md).

### Project structure

```text
app/
  main.py           FastAPI server and API
  config.py         every threshold and setting, with its meaning
  export.py         Excel and CSV files
  pipeline/         loading, calibration, segmentation, measurement, LAI, quality checks
  static/           interface, calibration sheets, sample photos
launcher.py         starts the server, opens the window, stops when it closes
tests/              automated tests and the real leaves they use
sample_images/      test photos with reference areas
validation/         comparison with ImageJ
docs/images/        screenshots
leafarea.spec       PyInstaller build
installer.iss       Windows installer (Inno Setup)
```

**Built with** [FastAPI](https://fastapi.tiangolo.com), [OpenCV](https://opencv.org), [NumPy](https://numpy.org), [scikit-image](https://scikit-image.org), [pandas](https://pandas.pydata.org) and [PyInstaller](https://pyinstaller.org).

## Release notes

### 1.6.0 (not released yet)

- **New measuring method.** Shiny and pale parts of leaves are no longer left out, and coloured shadows stay out.
- **Lace-like leaves** are measured as one leaf, and single lobed leaves no longer raise the "touching" warning.
- **New interface** with light and dark themes and real leaf samples.
- **Changed export column:** `Otsu_Threshold` is now `Color_Threshold`.

> [!WARNING]
> Areas from 1.6.0 and earlier versions are not directly comparable. Version 1.5.6 can read too low, especially on shiny leaves. Within one study, measure every photo with the same version. It is recorded in the `Software_Version` column.

Published versions are on the [Releases page](https://github.com/ammarbinislamfahim/lai-app/releases).

## Contributing and support

Bug reports, questions and suggestions are welcome in the [issue tracker](https://github.com/ammarbinislamfahim/lai-app/issues). For a wrong measurement, please include the photo if you may share it, the exported file and the app version. Issues are public, so leave out anything confidential.

To change the code, fork the repository, create a branch, make sure the tests pass, and open a pull request. If you change how leaves are measured, add a test with a real leaf and update the [accuracy](#accuracy) table.

## Citation

If you use this software in your research, please cite it and state the version you used. **Cite this repository** on the GitHub page gives APA and BibTeX from [`CITATION.cff`](CITATION.cff), or use:

```bibtex
@software{leafarea_lai_analyzer,
  author  = {{LeafArea \& LAI Research Team}},
  title   = {{LeafArea \& LAI Analyzer: Deterministic Scientific Leaf Surface Area and Leaf Area Index Pipeline}},
  year    = {2026},
  version = {1.6.0},
  license = {MIT},
  url     = {https://github.com/ammarbinislamfahim/lai-app}
}
```

## License and credits

The code is released under the [MIT License](LICENSE).

The following material is **not** covered by the MIT License:

- **Leaf images** in the samples, the test photos, the interface and the screenshots are adapted from scans by Dmitry Makeev (CC BY-SA 4.0) and Andrew Butko (CC BY-SA 3.0) on Wikimedia Commons. See the [sample credits](app/static/samples/CREDITS.md) and [test image credits](tests/leaves/CREDITS.md).
- **Fonts:** Bricolage Grotesque and Onest, under the [SIL Open Font License](app/static/fonts/OFL-LICENSE).
