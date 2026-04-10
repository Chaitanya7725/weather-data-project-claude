# Weather Data Fetcher

Python CLI tool that pulls weather forecast data from the Open-Meteo API
and exports it to CSV.

## Project origin

This project was imported from a git repository. The original Python
script fetches 7-day weather forecasts and writes them to CSV files.

## Tech stack

- Python 3.10+
- requests (HTTP client)
- pytest + pytest-mock + pytest-cov (testing)
- Open-Meteo API (free, no key required)

## Commands

- Install deps: `pip install -r requirements.txt`
- Run the script: `python src/weather_fetcher.py`
- Run all tests: `pytest tests/ -v` (coverage report printed automatically)
- Run a single test: `pytest tests/test_weather_fetcher.py::test_name -v`
- View HTML coverage report: open `htmlcov/index.html` after running tests

## Project structure

- `src/weather_fetcher.py` — main script with fetch_weather(),
  export_to_csv(), and main()
- `tests/test_weather_fetcher.py` — unit tests
- `weather_output.csv` — generated output (gitignored)

## Conventions

- Type hints on all function signatures
- Docstrings on all public functions
- Tests mock external HTTP calls — never hit the real API in tests
- CSV output always includes headers: date, temp_max, temp_min, precipitation

## Known constraints

- Open-Meteo free tier: max 10,000 requests/day
- Script runs as a one-shot CLI, not a long-running service
