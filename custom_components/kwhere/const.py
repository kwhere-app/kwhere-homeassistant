"""Constants for the kWhere integration."""

from __future__ import annotations

DOMAIN = "kwhere"
DEFAULT_URL = "https://api.kwhere.app"
APP_URL = "https://app.kwhere.app"
HELP_URL = "https://www.kwhere.app/hilfe/widgets-und-auto/home-assistant/"

CONF_API_KEY = "api_key"
CONF_URL = "url"

# Options: vehicles the user hid (new vehicles appear on their own) and wallbox meters per vehicle.
OPT_HIDDEN = "hidden_vehicles"
OPT_METERS = "meters"

SOC_SOURCES = ["obd", "trip", "charging", "assumed"]
