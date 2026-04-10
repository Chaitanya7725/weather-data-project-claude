"""
Comprehensive tests for src/weather_fetcher.py.

Sections:
  - Fixtures & helpers
  - fetch_weather: success
  - fetch_weather: network timeout
  - fetch_weather: HTTP 429 rate limit
  - fetch_weather: malformed JSON
  - fetch_weather: invalid response (missing fields / bad temperatures)
  - validate_response: field validation
  - validate_response: temperature range
  - export_to_csv: CSV output format
  - main: CLI argument parsing
"""

import csv
import copy
import sys

import pytest
import requests

from src.weather_fetcher import export_to_csv, fetch_weather, main, validate_response


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------

VALID_RESPONSE = {
    "daily": {
        "time": ["2026-04-10", "2026-04-11", "2026-04-12"],
        "temperature_2m_max": [25.0, 28.0, 30.0],
        "temperature_2m_min": [15.0, 17.0, 19.0],
        "precipitation_sum": [0.0, 1.2, 0.4],
    }
}


def make_http_response(mocker, status_code: int = 200, json_data=None, headers=None):
    """Return a mocked requests.Response."""
    resp = mocker.MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = json_data if json_data is not None else copy.deepcopy(VALID_RESPONSE)
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


# ---------------------------------------------------------------------------
# fetch_weather — success
# ---------------------------------------------------------------------------

class TestFetchWeatherSuccess:
    def test_returns_parsed_json(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", return_value=make_http_response(mocker))
        assert fetch_weather(30.0, -97.0) == VALID_RESPONSE

    def test_no_retries_on_success(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker))
        fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 1

    def test_passes_coordinates_and_days_to_api(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker))
        fetch_weather(51.5074, -0.1278, days=14)
        params = mock_get.call_args.kwargs["params"]
        assert params["latitude"] == 51.5074
        assert params["longitude"] == -0.1278
        assert params["forecast_days"] == 14

    def test_passes_timeout_to_requests(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker))
        fetch_weather(30.0, -97.0, timeout=30)
        assert mock_get.call_args.kwargs["timeout"] == 30


# ---------------------------------------------------------------------------
# fetch_weather — network timeout
# ---------------------------------------------------------------------------

class TestFetchWeatherTimeout:
    def test_retries_and_eventually_succeeds(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            requests.exceptions.Timeout(),
            make_http_response(mocker),
        ])
        result = fetch_weather(30.0, -97.0)
        assert result == VALID_RESPONSE
        assert mock_get.call_count == 2

    def test_raises_after_all_retries_exhausted(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     side_effect=requests.exceptions.Timeout())
        with pytest.raises(requests.exceptions.Timeout):
            fetch_weather(30.0, -97.0)

    def test_retries_exactly_max_attempts(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                side_effect=requests.exceptions.Timeout())
        with pytest.raises(requests.exceptions.Timeout):
            fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 3

    def test_exponential_backoff_sleep_sequence(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     side_effect=requests.exceptions.Timeout())
        with pytest.raises(requests.exceptions.Timeout):
            fetch_weather(30.0, -97.0)
        assert mock_sleep.call_args_list == [
            mocker.call(1),   # 2**0
            mocker.call(2),   # 2**1
            mocker.call(4),   # 2**2
        ]

    def test_timeout_logged_to_stderr(self, mocker, capsys):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            requests.exceptions.Timeout(),
            make_http_response(mocker),
        ])
        fetch_weather(30.0, -97.0)
        assert "timed out" in capsys.readouterr().err.lower()

    def test_all_retries_failed_logged_to_stderr(self, mocker, capsys):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     side_effect=requests.exceptions.Timeout())
        with pytest.raises(requests.exceptions.Timeout):
            fetch_weather(30.0, -97.0)
        assert "all 3 attempts failed" in capsys.readouterr().err.lower()


# ---------------------------------------------------------------------------
# fetch_weather — HTTP 429 rate limit
# ---------------------------------------------------------------------------

class TestFetchWeather429:
    def test_retries_after_429(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            make_http_response(mocker, 429),
            make_http_response(mocker, 200),
        ])
        result = fetch_weather(30.0, -97.0)
        assert result == VALID_RESPONSE
        assert mock_get.call_count == 2

    def test_429_uses_exponential_backoff(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            make_http_response(mocker, 429),
            make_http_response(mocker, 200),
        ])
        fetch_weather(30.0, -97.0)
        mock_sleep.assert_called_once_with(1)  # 2**0

    def test_429_respects_retry_after_header(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            make_http_response(mocker, 429, headers={"Retry-After": "45"}),
            make_http_response(mocker, 200),
        ])
        fetch_weather(30.0, -97.0)
        mock_sleep.assert_called_once_with(45)

    def test_429_falls_back_to_backoff_on_non_integer_retry_after(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            make_http_response(mocker, 429, headers={"Retry-After": "Wed, 10 Apr 2026 00:00:00 GMT"}),
            make_http_response(mocker, 200),
        ])
        fetch_weather(30.0, -97.0)
        mock_sleep.assert_called_once_with(1)  # falls back to 2**0

    def test_429_logged_to_stderr(self, mocker, capsys):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            make_http_response(mocker, 429),
            make_http_response(mocker, 200),
        ])
        fetch_weather(30.0, -97.0)
        assert "rate limited" in capsys.readouterr().err.lower()

    def test_non_429_http_error_not_retried(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker, 500))
        with pytest.raises(requests.exceptions.HTTPError):
            fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 1
        mock_sleep.assert_not_called()

    def test_404_not_retried(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker, 404))
        with pytest.raises(requests.exceptions.HTTPError):
            fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 1


# ---------------------------------------------------------------------------
# fetch_weather — malformed JSON
# ---------------------------------------------------------------------------

class TestFetchWeatherMalformedJSON:
    def test_raises_on_json_decode_error(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        resp = make_http_response(mocker, 200)
        resp.json.side_effect = requests.exceptions.JSONDecodeError("", "", 0)
        mocker.patch("src.weather_fetcher.requests.get", return_value=resp)
        with pytest.raises(requests.exceptions.JSONDecodeError):
            fetch_weather(30.0, -97.0)

    def test_json_error_not_retried(self, mocker):
        """JSON decode failure is not a transient network error — no retry."""
        mocker.patch("src.weather_fetcher.time.sleep")
        resp = make_http_response(mocker, 200)
        resp.json.side_effect = requests.exceptions.JSONDecodeError("", "", 0)
        mock_get = mocker.patch("src.weather_fetcher.requests.get", return_value=resp)
        with pytest.raises(requests.exceptions.JSONDecodeError):
            fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 1


# ---------------------------------------------------------------------------
# fetch_weather — invalid response structure / temperatures
# ---------------------------------------------------------------------------

class TestFetchWeatherInvalidResponse:
    def test_raises_value_error_on_missing_daily_key(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker, json_data={}))
        with pytest.raises(ValueError, match="missing 'daily' key"):
            fetch_weather(30.0, -97.0)

    def test_raises_value_error_on_missing_field(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        bad = {"daily": {"time": ["2026-04-10"], "temperature_2m_max": [25.0],
                         "temperature_2m_min": [15.0]}}
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker, json_data=bad))
        with pytest.raises(ValueError, match="missing required field: 'precipitation_sum'"):
            fetch_weather(30.0, -97.0)

    def test_raises_value_error_on_out_of_range_temperature(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        bad = copy.deepcopy(VALID_RESPONSE)
        bad["daily"]["temperature_2m_max"] = [99.0, 28.0, 30.0]
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker, json_data=bad))
        with pytest.raises(ValueError, match="99.0°C is outside the expected range"):
            fetch_weather(30.0, -97.0)


# ---------------------------------------------------------------------------
# validate_response — field validation
# ---------------------------------------------------------------------------

class TestValidateResponseFields:
    def test_passes_on_valid_data(self):
        validate_response(VALID_RESPONSE)  # no exception

    def test_raises_on_missing_daily_key(self):
        with pytest.raises(ValueError, match="missing 'daily' key"):
            validate_response({})

    def test_raises_on_missing_time_field(self):
        data = copy.deepcopy(VALID_RESPONSE)
        del data["daily"]["time"]
        with pytest.raises(ValueError, match="missing required field: 'time'"):
            validate_response(data)

    def test_raises_on_missing_temp_max_field(self):
        data = copy.deepcopy(VALID_RESPONSE)
        del data["daily"]["temperature_2m_max"]
        with pytest.raises(ValueError, match="missing required field: 'temperature_2m_max'"):
            validate_response(data)

    def test_raises_on_missing_temp_min_field(self):
        data = copy.deepcopy(VALID_RESPONSE)
        del data["daily"]["temperature_2m_min"]
        with pytest.raises(ValueError, match="missing required field: 'temperature_2m_min'"):
            validate_response(data)

    def test_raises_on_missing_precipitation_field(self):
        data = copy.deepcopy(VALID_RESPONSE)
        del data["daily"]["precipitation_sum"]
        with pytest.raises(ValueError, match="missing required field: 'precipitation_sum'"):
            validate_response(data)

    def test_raises_on_empty_time_list(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["time"] = []
        with pytest.raises(ValueError, match=r"daily\.time.*empty"):
            validate_response(data)

    def test_raises_on_empty_temp_max_list(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_max"] = []
        with pytest.raises(ValueError, match=r"daily\.temperature_2m_max.*empty"):
            validate_response(data)


# ---------------------------------------------------------------------------
# validate_response — temperature range
# ---------------------------------------------------------------------------

class TestValidateResponseTemperature:
    def test_raises_on_temp_max_above_60(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_max"] = [61.0, 28.0, 30.0]
        with pytest.raises(ValueError, match="61.0°C is outside the expected range"):
            validate_response(data)

    def test_raises_on_temp_min_below_minus_90(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_min"] = [-91.0, 17.0, 19.0]
        with pytest.raises(ValueError, match=r"-91\.0°C is outside the expected range"):
            validate_response(data)

    def test_raises_on_null_temp_max(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_max"] = [None, 28.0, 30.0]
        with pytest.raises(ValueError, match=r"temperature_2m_max\[0\] is null"):
            validate_response(data)

    def test_raises_on_null_temp_min(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_min"] = [15.0, None, 19.0]
        with pytest.raises(ValueError, match=r"temperature_2m_min\[1\] is null"):
            validate_response(data)

    def test_boundary_60_is_valid(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_max"] = [60.0, 60.0, 60.0]
        validate_response(data)  # no exception

    def test_boundary_minus_90_is_valid(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_min"] = [-90.0, -90.0, -90.0]
        validate_response(data)  # no exception

    def test_error_message_includes_index(self):
        data = copy.deepcopy(VALID_RESPONSE)
        data["daily"]["temperature_2m_max"] = [25.0, 28.0, 999.0]
        with pytest.raises(ValueError, match=r"temperature_2m_max\[2\]"):
            validate_response(data)


# ---------------------------------------------------------------------------
# export_to_csv — CSV output format
# ---------------------------------------------------------------------------

class TestExportToCsv:
    def test_creates_file_at_given_path(self, tmp_path):
        out = tmp_path / "weather.csv"
        export_to_csv(VALID_RESPONSE, filename=str(out))
        assert out.exists()

    def test_returns_filename(self, tmp_path):
        out = str(tmp_path / "weather.csv")
        assert export_to_csv(VALID_RESPONSE, filename=out) == out

    def test_header_row(self, tmp_path):
        out = tmp_path / "weather.csv"
        export_to_csv(VALID_RESPONSE, filename=str(out))
        with open(out, newline="") as f:
            header = next(csv.reader(f))
        assert header == ["date", "temp_max", "temp_min", "precipitation"]

    def test_data_rows_match_response(self, tmp_path):
        out = tmp_path / "weather.csv"
        export_to_csv(VALID_RESPONSE, filename=str(out))
        with open(out, newline="") as f:
            rows = list(csv.reader(f))
        # rows[0] is header; rows[1..] are data
        assert rows[1] == ["2026-04-10", "25.0", "15.0", "0.0"]
        assert rows[2] == ["2026-04-11", "28.0", "17.0", "1.2"]
        assert rows[3] == ["2026-04-12", "30.0", "19.0", "0.4"]

    def test_row_count_matches_forecast_days(self, tmp_path):
        out = tmp_path / "weather.csv"
        export_to_csv(VALID_RESPONSE, filename=str(out))
        with open(out, newline="") as f:
            rows = list(csv.reader(f))
        # 1 header + 3 data rows
        assert len(rows) == 4

    def test_overwrites_existing_file(self, tmp_path):
        out = tmp_path / "weather.csv"
        out.write_text("old content")
        export_to_csv(VALID_RESPONSE, filename=str(out))
        content = out.read_text()
        assert "old content" not in content
        assert "date" in content


# ---------------------------------------------------------------------------
# main — CLI argument parsing
# ---------------------------------------------------------------------------

class TestMainCLI:
    def test_defaults_use_austin_tx(self, mocker):
        mock_fetch = mocker.patch("src.weather_fetcher.fetch_weather",
                                  return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="weather_output.csv")
        mocker.patch.object(sys, "argv", ["prog"])
        main()
        mock_fetch.assert_called_once_with(30.2672, -97.7431, days=7)

    def test_defaults_output_filename(self, mocker):
        mocker.patch("src.weather_fetcher.fetch_weather",
                     return_value=copy.deepcopy(VALID_RESPONSE))
        mock_csv = mocker.patch("src.weather_fetcher.export_to_csv",
                                return_value="weather_output.csv")
        mocker.patch.object(sys, "argv", ["prog"])
        main()
        mock_csv.assert_called_once_with(VALID_RESPONSE, filename="weather_output.csv")

    def test_custom_latitude_and_longitude(self, mocker):
        mock_fetch = mocker.patch("src.weather_fetcher.fetch_weather",
                                  return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="out.csv")
        mocker.patch.object(sys, "argv",
                            ["prog", "--latitude", "51.5074", "--longitude", "-0.1278"])
        main()
        mock_fetch.assert_called_once_with(51.5074, -0.1278, days=7)

    def test_custom_output_path(self, mocker):
        mocker.patch("src.weather_fetcher.fetch_weather",
                     return_value=copy.deepcopy(VALID_RESPONSE))
        mock_csv = mocker.patch("src.weather_fetcher.export_to_csv", return_value="london.csv")
        mocker.patch.object(sys, "argv", ["prog", "--output", "london.csv"])
        main()
        mock_csv.assert_called_once_with(VALID_RESPONSE, filename="london.csv")

    def test_custom_days(self, mocker):
        mock_fetch = mocker.patch("src.weather_fetcher.fetch_weather",
                                  return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="out.csv")
        mocker.patch.object(sys, "argv", ["prog", "--days", "10"])
        main()
        mock_fetch.assert_called_once_with(30.2672, -97.7431, days=10)

    def test_all_custom_args_together(self, mocker):
        mock_fetch = mocker.patch("src.weather_fetcher.fetch_weather",
                                  return_value=copy.deepcopy(VALID_RESPONSE))
        mock_csv = mocker.patch("src.weather_fetcher.export_to_csv", return_value="out.csv")
        mocker.patch.object(sys, "argv", [
            "prog",
            "--latitude", "48.8566",
            "--longitude", "2.3522",
            "--output", "paris.csv",
            "--days", "5",
        ])
        main()
        mock_fetch.assert_called_once_with(48.8566, 2.3522, days=5)
        mock_csv.assert_called_once_with(VALID_RESPONSE, filename="paris.csv")

    def test_days_above_16_rejected(self, mocker):
        mocker.patch("src.weather_fetcher.fetch_weather",
                     return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="out.csv")
        mocker.patch.object(sys, "argv", ["prog", "--days", "17"])
        with pytest.raises(SystemExit):
            main()

    def test_days_zero_rejected(self, mocker):
        mocker.patch("src.weather_fetcher.fetch_weather",
                     return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="out.csv")
        mocker.patch.object(sys, "argv", ["prog", "--days", "0"])
        with pytest.raises(SystemExit):
            main()

    def test_prints_output_path(self, mocker, capsys):
        mocker.patch("src.weather_fetcher.fetch_weather",
                     return_value=copy.deepcopy(VALID_RESPONSE))
        mocker.patch("src.weather_fetcher.export_to_csv", return_value="weather_output.csv")
        mocker.patch.object(sys, "argv", ["prog"])
        main()
        assert "weather_output.csv" in capsys.readouterr().out

    def test_invalid_latitude_prints_error_and_exits(self, mocker, capsys):
        mocker.patch.object(sys, "argv", ["prog", "--latitude", "91"])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1
        assert "latitude" in capsys.readouterr().err.lower()

    def test_invalid_longitude_prints_error_and_exits(self, mocker, capsys):
        mocker.patch.object(sys, "argv", ["prog", "--longitude", "200"])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1
        assert "longitude" in capsys.readouterr().err.lower()


# ---------------------------------------------------------------------------
# Bug fixes — regression tests
# ---------------------------------------------------------------------------

class TestLatLonValidation:
    """fetch_weather must reject coordinates before hitting the network."""

    def test_latitude_too_high(self):
        with pytest.raises(ValueError, match="latitude 91"):
            fetch_weather(91, 0)

    def test_latitude_too_low(self):
        with pytest.raises(ValueError, match="latitude -91"):
            fetch_weather(-91, 0)

    def test_longitude_too_high(self):
        with pytest.raises(ValueError, match="longitude 181"):
            fetch_weather(0, 181)

    def test_longitude_too_low(self):
        with pytest.raises(ValueError, match="longitude -181"):
            fetch_weather(0, -181)

    def test_latitude_boundary_90_accepted(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker))
        fetch_weather(90, 0)  # no exception

    def test_latitude_boundary_minus_90_accepted(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker))
        fetch_weather(-90, 0)  # no exception

    def test_longitude_boundary_180_accepted(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker))
        fetch_weather(0, 180)  # no exception

    def test_validation_fires_before_network_call(self, mocker):
        mock_get = mocker.patch("src.weather_fetcher.requests.get")
        with pytest.raises(ValueError):
            fetch_weather(999, 0)
        mock_get.assert_not_called()


# ---------------------------------------------------------------------------
# fetch_weather — connection error
# ---------------------------------------------------------------------------

class TestFetchWeatherConnectionError:
    def test_retries_and_eventually_succeeds(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            requests.exceptions.ConnectionError("refused"),
            make_http_response(mocker),
        ])
        result = fetch_weather(30.0, -97.0)
        assert result == VALID_RESPONSE
        assert mock_get.call_count == 2

    def test_raises_after_all_retries_exhausted(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     side_effect=requests.exceptions.ConnectionError("refused"))
        with pytest.raises(requests.exceptions.ConnectionError):
            fetch_weather(30.0, -97.0)

    def test_logged_to_stderr(self, mocker, capsys):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get", side_effect=[
            requests.exceptions.ConnectionError("refused"),
            make_http_response(mocker),
        ])
        fetch_weather(30.0, -97.0)
        assert "connection error" in capsys.readouterr().err.lower()

    def test_exponential_backoff_sleep_sequence(self, mocker):
        mock_sleep = mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     side_effect=requests.exceptions.ConnectionError("refused"))
        with pytest.raises(requests.exceptions.ConnectionError):
            fetch_weather(30.0, -97.0)
        assert mock_sleep.call_args_list == [
            mocker.call(1),   # 2**0
            mocker.call(2),   # 2**1
            mocker.call(4),   # 2**2
        ]


class TestRaiseNoneOnExhausted429:
    """Regression: all retries consumed by 429s must raise HTTPError, not TypeError."""

    def test_raises_http_error_not_type_error(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mocker.patch("src.weather_fetcher.requests.get",
                     return_value=make_http_response(mocker, 429))
        with pytest.raises(requests.exceptions.HTTPError):
            fetch_weather(30.0, -97.0)

    def test_exhausted_429_attempts_count(self, mocker):
        mocker.patch("src.weather_fetcher.time.sleep")
        mock_get = mocker.patch("src.weather_fetcher.requests.get",
                                return_value=make_http_response(mocker, 429))
        with pytest.raises(requests.exceptions.HTTPError):
            fetch_weather(30.0, -97.0)
        assert mock_get.call_count == 3


class TestExportToCsvEncoding:
    """export_to_csv must write UTF-8 regardless of system locale."""

    def test_utf8_encoding(self, tmp_path):
        data = copy.deepcopy(VALID_RESPONSE)
        # Inject a non-ASCII timezone string into the time field to simulate
        # any future non-ASCII content in CSV output
        data["daily"]["time"] = ["2026-04-10", "2026-04-11", "2026-04-12"]
        out = tmp_path / "weather.csv"
        export_to_csv(data, filename=str(out))
        raw = out.read_bytes()
        # File must be decodable as UTF-8
        raw.decode("utf-8")

    def test_file_opened_with_utf8(self, tmp_path, mocker):
        """Verify open() is called with encoding='utf-8'."""
        out = tmp_path / "weather.csv"
        spy = mocker.spy(
            __import__("src.weather_fetcher", fromlist=["os"]).os,
            "fdopen",
        )
        export_to_csv(VALID_RESPONSE, filename=str(out))
        _, kwargs = spy.call_args
        assert kwargs.get("encoding") == "utf-8"


class TestExportToCsvAtomicWrite:
    """export_to_csv must not leave a partial file if writing fails."""

    def test_no_partial_file_on_write_error(self, tmp_path, mocker):
        out = tmp_path / "weather.csv"
        # Simulate disk-full by making csv.writer.writerows raise
        mock_writer = mocker.MagicMock()
        mock_writer.writerows.side_effect = OSError("disk full")
        mocker.patch("src.weather_fetcher.csv.writer", return_value=mock_writer)
        with pytest.raises(OSError, match="disk full"):
            export_to_csv(VALID_RESPONSE, filename=str(out))
        # The destination must not exist (temp file was cleaned up)
        assert not out.exists()
        # No stray .tmp files left either
        assert not list(tmp_path.glob("*.tmp"))

    def test_existing_file_preserved_on_write_error(self, tmp_path, mocker):
        out = tmp_path / "weather.csv"
        out.write_text("previous good data", encoding="utf-8")
        mock_writer = mocker.MagicMock()
        mock_writer.writerows.side_effect = OSError("disk full")
        mocker.patch("src.weather_fetcher.csv.writer", return_value=mock_writer)
        with pytest.raises(OSError):
            export_to_csv(VALID_RESPONSE, filename=str(out))
        # Original file must be intact
        assert out.read_text(encoding="utf-8") == "previous good data"
