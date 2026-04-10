# Weather Data Fetcher

A Python CLI tool that pulls 7-day weather forecasts from the [Open-Meteo API](https://open-meteo.com/) and exports them to CSV. No API key required.

## Requirements

- Python 3.10+

## Setup

```bash
# Clone the repo, then create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Usage

```bash
# Fetch forecast for the default location (Austin, TX) — 7 days
python src/weather_fetcher.py

# Custom coordinates
python src/weather_fetcher.py --latitude 51.5074 --longitude -0.1278

# Custom forecast window (1–16 days) and output file
python src/weather_fetcher.py --latitude 48.8566 --longitude 2.3522 --days 10 --output paris.csv
```

### Arguments

| Argument | Default | Description |
|---|---|---|
| `--latitude` | `30.2672` | Latitude in decimal degrees (−90 to 90) |
| `--longitude` | `-97.7431` | Longitude in decimal degrees (−180 to 180) |
| `--days` | `7` | Forecast days to fetch (1–16) |
| `--output` | `weather_output.csv` | Output CSV file path |

### Output format

The CSV always includes these columns:

```
date,temp_max,temp_min,precipitation
2026-04-10,25.0,15.0,0.0
2026-04-11,28.0,17.0,1.2
...
```

## Running tests

```bash
# Run all tests with coverage summary
pytest tests/ -v

# Run a single test
pytest tests/test_weather_fetcher.py::TestFetchWeatherSuccess::test_returns_parsed_json -v

# Open the HTML coverage report
open htmlcov/index.html   # macOS
xdg-open htmlcov/index.html  # Linux
```

## Project structure

```
src/
  weather_fetcher.py   # fetch_weather(), export_to_csv(), main()
tests/
  test_weather_fetcher.py
requirements.txt
pytest.ini
```
