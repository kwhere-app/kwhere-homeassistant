"""Constants for the kWhere integration."""

from __future__ import annotations

DOMAIN = "kwhere"
DEFAULT_URL = "https://api.kwhere.app"
APP_URL = "https://app.kwhere.app"
HELP_URL = "https://www.kwhere.app/hilfe/home-assistant/integration-einrichten/"

CONF_API_KEY = "api_key"
CONF_URL = "url"

# Options: vehicles the user hid (new vehicles appear on their own) and wallbox meters per vehicle.
OPT_HIDDEN = "hidden_vehicles"
OPT_METERS = "meters"

SOC_SOURCES = ["obd", "trip", "charging", "assumed"]

# Shared charging stations are devices of their own: identifier "station_<id>".
STATION_PREFIX = "station_"
# "unknown" from the server becomes the Home Assistant state unknown, so it is no option here.
STATION_STATES = ["available", "occupied", "out_of_order"]
ADVICE_VERDICTS = ["enough", "charge", "too_far"]
# Stations from this power (kW DC) count as fast chargers.
FAST_KW = 50
