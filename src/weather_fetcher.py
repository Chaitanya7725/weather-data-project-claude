# src/weather_fetcher.py
import requests
import csv
from datetime import datetime

def fetch_weather(latitude: float, longitude: float) -> dict:
    """Fetch current weather data from Open-Meteo API."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current_weather": True,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        "timezone": "auto",
        "forecast_days": 7,
    }
    response = requests.get(url, params=params)
    response.raise_for_status()
    return response.json()

def export_to_csv(data: dict, filename: str = "weather_output.csv") -> str:
    """Export weather forecast data to CSV."""
    daily = data.get("daily", {})
    rows = zip(
        daily.get("time", []),
        daily.get("temperature_2m_max", []),
        daily.get("temperature_2m_min", []),
        daily.get("precipitation_sum", []),
    )
    with open(filename, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "temp_max", "temp_min", "precipitation"])
        writer.writerows(rows)
    return filename

def main():
    # Default: Austin, TX
    data = fetch_weather(30.2672, -97.7431)
    outfile = export_to_csv(data)
    print(f"Weather data exported to {outfile}")

if __name__ == "__main__":
    main()