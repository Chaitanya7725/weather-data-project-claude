# src/weather_fetcher.py
import argparse
import csv
import os
import sys
import tempfile
import time
import requests

_MAX_RETRIES = 3
_BACKOFF_BASE = 2  # seconds

_REQUIRED_DAILY_FIELDS = ("time", "temperature_2m_max", "temperature_2m_min", "precipitation_sum")
_TEMP_MIN = -90.0
_TEMP_MAX = 60.0


def validate_response(data: dict) -> None:
    """Validate an Open-Meteo API response.

    Checks that the 'daily' key is present, all expected fields exist and are
    non-empty, and that every temperature value falls within -90 to 60°C.

    Raises:
        ValueError: with a descriptive message if any check fails.
    """
    if "daily" not in data:
        raise ValueError("Response missing 'daily' key.")

    daily = data["daily"]

    for field in _REQUIRED_DAILY_FIELDS:
        if field not in daily:
            raise ValueError(f"Response 'daily' missing required field: '{field}'.")
        if not daily[field]:
            raise ValueError(f"Response 'daily.{field}' is empty.")

    for temp_field in ("temperature_2m_max", "temperature_2m_min"):
        for i, value in enumerate(daily[temp_field]):
            if value is None:
                raise ValueError(f"daily.{temp_field}[{i}] is null.")
            if not (_TEMP_MIN <= value <= _TEMP_MAX):
                raise ValueError(
                    f"daily.{temp_field}[{i}] value {value}°C is outside the "
                    f"expected range [{_TEMP_MIN}, {_TEMP_MAX}]°C."
                )


def fetch_weather(
    latitude: float, longitude: float, days: int = 7, timeout: int = 10
) -> dict:
    """Fetch current weather data from Open-Meteo API.

    Retries up to 3 times with exponential backoff on network timeouts and
    429 rate-limit responses. Other 4xx/5xx errors are raised immediately.
    All retry activity is logged to stderr.

    Raises:
        ValueError: if latitude or longitude are out of valid range.
    """
    if not (-90 <= latitude <= 90):
        raise ValueError(f"latitude {latitude} is out of range [-90, 90].")
    if not (-180 <= longitude <= 180):
        raise ValueError(f"longitude {longitude} is out of range [-180, 180].")

    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current_weather": True,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        "timezone": "auto",
        "forecast_days": days,
    }

    last_exc: Exception | None = None

    for attempt in range(_MAX_RETRIES):
        try:
            response = requests.get(url, params=params, timeout=timeout)

            if response.status_code == 429:
                wait = _BACKOFF_BASE ** attempt
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    try:
                        wait = int(retry_after)
                    except ValueError:
                        pass
                print(
                    f"[weather_fetcher] Rate limited (429). "
                    f"Retrying in {wait}s (attempt {attempt + 1}/{_MAX_RETRIES}).",
                    file=sys.stderr,
                )
                last_exc = requests.exceptions.HTTPError(
                    f"429 rate limit on attempt {attempt + 1}", response=response
                )
                time.sleep(wait)
                continue

            response.raise_for_status()
            data = response.json()
            validate_response(data)
            return data

        except requests.exceptions.Timeout as exc:
            last_exc = exc
            wait = _BACKOFF_BASE ** attempt
            print(
                f"[weather_fetcher] Request timed out. "
                f"Retrying in {wait}s (attempt {attempt + 1}/{_MAX_RETRIES}).",
                file=sys.stderr,
            )
            time.sleep(wait)

        except requests.exceptions.ConnectionError as exc:
            last_exc = exc
            wait = _BACKOFF_BASE ** attempt
            print(
                f"[weather_fetcher] Connection error: {exc}. "
                f"Retrying in {wait}s (attempt {attempt + 1}/{_MAX_RETRIES}).",
                file=sys.stderr,
            )
            time.sleep(wait)

        except requests.exceptions.HTTPError as exc:
            # Non-429 HTTP errors are not retried
            print(f"[weather_fetcher] HTTP error: {exc}.", file=sys.stderr)
            raise

    print(
        f"[weather_fetcher] All {_MAX_RETRIES} attempts failed.",
        file=sys.stderr,
    )
    raise last_exc  # type: ignore[misc]

def export_to_csv(data: dict, filename: str = "weather_output.csv") -> str:
    """Export weather forecast data to CSV.

    Writes atomically: data is flushed to a temp file in the same directory,
    then renamed into place so a crash mid-write never leaves a partial file.
    Output is always UTF-8 encoded.
    """
    daily = data.get("daily", {})
    rows = list(zip(
        daily.get("time", []),
        daily.get("temperature_2m_max", []),
        daily.get("temperature_2m_min", []),
        daily.get("precipitation_sum", []),
    ))
    dest_dir = os.path.dirname(os.path.abspath(filename))
    fd, tmp_path = tempfile.mkstemp(dir=dest_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "temp_max", "temp_min", "precipitation"])
            writer.writerows(rows)
        os.replace(tmp_path, filename)
    except Exception:
        os.unlink(tmp_path)
        raise
    return filename

def main() -> None:
    """Entry point with CLI argument parsing."""
    parser = argparse.ArgumentParser(description="Fetch weather forecast from Open-Meteo.")
    parser.add_argument("--latitude", type=float, default=30.2672, help="Latitude (default: Austin, TX)")
    parser.add_argument("--longitude", type=float, default=-97.7431, help="Longitude (default: Austin, TX)")
    parser.add_argument("--output", default="weather_output.csv", help="Output CSV file path")
    parser.add_argument("--days", type=int, default=7, choices=range(1, 17), metavar="DAYS",
                        help="Forecast days 1–16 (default: 7)")
    args = parser.parse_args()

    try:
        data = fetch_weather(args.latitude, args.longitude, days=args.days)
        outfile = export_to_csv(data, filename=args.output)
        print(f"Weather data exported to {outfile}")
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()