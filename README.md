# Wood Industry Sites Detection

> **Automated detection of wood industry sites using remote sensing and machine learning.**

[![Status: Work in Progress](https://img.shields.io/badge/status-work%20in%20progress-orange)](#)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org)

*Note: This repository is at the **project start phase**. The code, structure, pipelines, and documentation are under active initial development and are subject to significant changes.*

This repository is designed to host pipelines intended to collect remote sensing imagery and leverage this information within machine learning models to automatically detect, classify, and map wood industry sites (such as sawmills, pulp plants, and panel plants) in Germany.

---

## 📌 Project Overview and Objective
Identifying wood industry sites denotes crucial information for monitoring the timber market and allows for designing survey samples to gather empirical data on e.g. wood resource use. This project aims to leverage high-resolution satellite/aerial imagery and machine learning architectures to identify wood industry sites across Germany.

The **main objective is the reliable identification and georeferencing of wood industry sites in Germany** from satellite/aerial imagery.

### Planned Key Features
* **Acquisition:** fetch high-resolution aerial imagery from WMS services for tiles planned from hand-drawn site polygons; store them as GeoTIFF tiles with metadata.
* **Preparation:** cut tiles into chips and convert them into the format the model needs.
* **Training:** train computer vision models for geospatial object detection, e.g. YOLO.
* **Prediction:** apply trained models to new areas and output geo-referenced detections as GIS layers.
* **Review:** people confirm or reject detections before they are used.

**Architecture:** how the modules work together and how the code is structured is described in
[docs/concept.md](docs/concept.md), [docs/oop-roles.md](docs/oop-roles.md) and the
*v3-architecture* tab of [docs/code-architecture.drawio](docs/code-architecture.drawio).

---

## 🏗️ Repository Structure (Target Layout)
*This layout reflects the intended structure and may evolve during initial development.*

```text
wood-industry-sites-detection/
├── data/                       # Local data, never committed [gitignored]
│   ├── raw/                    # Module 1 output: polygon GeoPackage; image archive (GeoTIFF tiles + manifest.csv, see docs/contracts/)
│   ├── processed/              # Module 2 output: training/ and prediction/ data in model format
│   ├── weights/                # Module 3 output: trained models
│   ├── results/                # Module 4 output: detections
│   └── review/                 # Module 5 output: human decisions on the results
├── docs/                       # Architecture concept, coding roles, diagrams
│   ├── contracts/              # File layouts passed between modules
│   └── decisions/              # Decisions that shape the code
├── src/woodsites/              # Source code: one installable package, one subpackage per module
│   ├── acquisition/            # Module 1: fetch and store imagery (built)
│   ├── preparation/            # Module 2: chips and model input
│   ├── training/               # Module 3: model training
│   ├── prediction/             # Module 4: detection on new areas
│   ├── review/                 # Module 5: confirm or reject detections
│   └── manual_qgis_helpers/    # Helpers for drawing polygons in QGIS (not a pipeline module)
├── configs/                    # Settings: paths, map servers, logging (*.example.toml are the templates)
├── authentification/           # Credentials, once a service needs them; none does yet [gitignored]
├── logs/                       # One log file per module [gitignored]
├── tests/                      # Unit tests, one folder per module (pytest)
├── pyproject.toml              # Package definition and dependencies
├── requirements.txt            # The same dependencies, for pip install -r
├── LICENSE                     # MIT License
└── README.md                   # Project documentation
```

All modules live in one package. It is installed under the name `woodsites-detection` and is called `woodsites` in the code (`import woodsites…`, `python -m woodsites.acquisition`); see [docs/decisions/0001](docs/decisions/0001-one-package-shared-code.md) and [0008](docs/decisions/0008-installed-name-woodsites-detection.md).

---

## ⚙️ Getting Started

### Prerequisites
* Python 3.12 or higher **with GDAL** (Python bindings `osgeo`). GDAL cannot be installed
  reliably with pip on Windows; use the Python that comes with QGIS / OSGeo4W (on Windows:
  the *OSGeo4W Shell*) or a conda environment with `gdal`.
* numpy (included in QGIS / OSGeo4W).

### Installation (Initial Setup)
1. **Clone the repository:**
   ```bash
   git clone https://github.com/TI-Wood-Resource-Monitoring/wood-industry-sites-detection.git
   cd wood-industry-sites-detection
   ```

2. **Install the package** (editable, with the test tools), in the Python that has GDAL:
   ```bash
   python -m pip install --user -e .[dev]
   ```
   (`pip install -r requirements.txt` installs the same dependencies without the package.)

3. **Create the two settings files** from their templates and fill in your paths and map
   servers (both files are git-ignored):
   ```bash
   copy configs\config.example.toml configs\config.toml
   copy configs\wms_services.example.toml configs\wms_services.toml
   ```
   (On Linux / macOS: `cp` and forward slashes.)
   Another settings file can be named in the environment variable `WOODSITES_CONFIG`; the
   server table must lie next to it.

4. **Run the tests** from the repository folder; the last line must say "passed":
   ```bash
   python -m pytest
   python -m mypy
   ```

---

## 🚀 Usage (Draft Workflows)

### 1. Acquisition
Plans tiles from the site polygons, compares the plan with the image archive, fetches every
missing tile from the WMS of its federal state, saves it as a GeoTIFF and records it in the
archive's `manifest.csv` ([format](docs/contracts/manifest.md)). Run from the repository folder:
```bash
python -m woodsites.acquisition --dry-run
```

| Options after `python -m woodsites.acquisition` | What happens |
|---|---|
| `--dry-run` | plan and compare with the scratch archive; nothing is fetched |
| `--dry-run --real` | plan and compare with the real archive (read-only) |
| *(none)* | fetch what is missing into the scratch archive |
| `--real` | fetch what is missing into the **real** archive |
| `--only Hessen` | only the tiles of one state |
| `--limit 10` | at most 10 tiles in this run |

* Without `--real` nothing is written into the real archive; a stored tile is never
  overwritten ([decision 0004](docs/decisions/0004-scratch-archive-never-overwrite.md)).
* A run can be stopped and started again at any time: it continues with the missing tiles.
* A tile that fails is logged and the run goes on; after three failures in a row a state is
  skipped for this run. Start the same command again later to fetch the rest. A damaged or
  completely empty (white or black) picture also counts as a failure and is not stored.
* Keep `manifest.csv` closed in other programs (Excel locks it) and never move it: a folder
  without it counts as a new, empty archive.
* `--dry-run` can be combined with all other options; it then says how many tiles the same
  command would fetch.
* Console: progress and summary; full log in `logs/acquisition.log`. Exit code 0: done;
  1: tiles failed, or the run stopped or crashed (see the log); 2: wrong options or settings.

### 2. Preparation
…
```bash
# Workflow example to be defined
```

### 3. Training
…
```bash
# Workflow example to be defined
```

### 4. Prediction
…
```bash
# Workflow example to be defined
```

### 5. Review
…
```bash
# Workflow example to be defined
```

---

## 📊 Model Performance & Results
Summary of the model metrics:
… *(Evaluation benchmarks will be added once initial models are trained)*

---

## 🗺️ Roadmap
1. **Architecture:** design of the system and of Module 1 (Acquisition). *In progress.*
2. **Module 1 · Acquisition:** build and test. *Built and checked against the existing archive; under review.*
3. **Modules 2–5:** plan and build, one after another. *Later.*

---

## 🤖 AI Assistance Disclaimer
**This entire project uses the support of artificial intelligence (AI).** Final verification, scientific validity, and domain-specific integration remain managed and validated by the contributors to this repository.

---

## 📜 License
See LICENSE for more information.

---

## 📞 Contact
@SGlasenapp (sebastian.glasenapp@thuenen.de)
