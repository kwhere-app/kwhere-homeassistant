# kWhere for Home Assistant

State of charge, range, trips and charging sessions of your electric car, from the [kWhere](https://www.kwhere.app) app, in Home Assistant. Changes arrive within seconds. Home Assistant does **not** need to be reachable from the internet.

Needs **kWhere Premium**.

[Deutsch weiter unten](#deutsch)

## Installation

1. In HACS, search for **kWhere** and download it, or use the button below. Restart Home Assistant.

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kwhere-app&repository=kwhere-homeassistant&category=integration)

2. In the kWhere app, open **Menu → Settings → Home Assistant** and create a key for the integration.
3. In Home Assistant, go to **Settings → Devices & services → Add integration → kWhere** and paste the key.

Every car appears as a device. A car shows up once the app has shared its state, for example after the next trip or when you open the app.

## Entities per car

| Entity | Notes |
| --- | --- |
| State of charge | % |
| State of charge source | OBD adapter, calculated from trips, from charging session, assumed |
| State of charge time | when the state of charge was measured |
| Range | plus urban, rural and motorway (disabled by default) |
| Outside temperature | |
| Distance / consumption this week | |
| Last trip | distance, energy, consumption, end |
| Last charging session | energy, cost, end |
| AC charging efficiency | diagnostic |
| Recording trip | binary sensor |
| Trip / Charging session | event entities (`trip_ended`, `charging_saved`) with the figures as attributes |
| State of charge (estimated) | only with a wallbox meter set in the options, keeps counting while charging |
| Distance, energy charged, charging cost, savings this month / this year | consumption and home charging share disabled by default |
| Needed state of charge, charging advice | what the app advises for tomorrow (`enough`, `charge`, `too_far`) |
| Battery health | % (estimate of the app) |
| 12 V battery | last voltage measured with the OBD adapter |
| Next reminder, reminder due | service, inspection, insurance and your own reminders |
| Tyre change advised | binary sensor, target `summer` or `winter` as attribute |

## Charging stations

In the app (Menu → Settings → Home Assistant) you can share your favorite charging stations with the integration (up to 20). Every shared station appears as a device:

| Entity | Notes |
| --- | --- |
| Free charge points, charge point free | live, where the operator publishes the status |
| Free fast chargers | only stations with 50 kW or more |
| Status | `available`, `occupied`, `out_of_order` |
| Usual occupancy | % for this hour, the next 12 hours as attribute |
| Usually free from | next hour with usually low occupancy |
| Price AC / DC | list price without a contract, where known |

## Action `kwhere.report_charging`

Stores a wallbox charging session in kWhere (start, end, energy, optionally cost, currency, solar share, state of charge). The app merges it with a session it recorded itself. Returns the session ID.

## Blueprints

HACS does not install blueprints. Import them with one click (or from [`blueprints/automation/kwhere`](blueprints/automation/kwhere)):

- **Report wallbox charging**: watches the wallbox and calls the action after each session. [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-report-charging.yaml)
- **Charge to a target state of charge**: switches the wallbox off at the target, optionally taken from a sensor such as "Needed state of charge". [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-charge-to-target.yaml)
- **Reminder to plug in**: notifies your phone after a trip if the state of charge is low. [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-plug-in-reminder.yaml)

## Options

- Which cars to show.
- A wallbox energy meter per car for the estimated state of charge.

## Privacy

While the key exists, the app uploads the latest state of your cars to the kWhere server (only the latest state, no history and no locations; place names are names of your saved places). Shared charging stations are only uploaded while you share them (IDs and names of public stations). Revoking the key in the app deletes all of it. Details: [privacy policy](https://www.kwhere.app/datenschutz/#home-assistant).

## Without this integration

If you prefer a direct connection without the kWhere server, the app can also send to a Home Assistant webhook; a YAML package is available in the [kWhere help](https://www.kwhere.app/hilfe/home-assistant/integration-einrichten/).

## Development

```sh
python3.13 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

---

## Deutsch

Ladestand, Reichweite, Fahrten und Ladevorgänge deines E-Autos aus der App [kWhere](https://www.kwhere.app) in Home Assistant. Änderungen kommen in Sekunden an. Home Assistant muss **nicht** aus dem Internet erreichbar sein. Setzt **kWhere Premium** voraus.

### Einrichtung

1. In HACS nach **kWhere** suchen und herunterladen (oder über den Knopf oben), Home Assistant neu starten.
2. In der kWhere-App **Menü → Einstellungen → Home Assistant** öffnen und einen Schlüssel für die Integration erstellen.
3. In Home Assistant **Einstellungen → Geräte & Dienste → Integration hinzufügen → kWhere** und den Schlüssel einfügen.

Jedes Auto erscheint als Gerät, sobald die App seinen Stand geteilt hat (etwa nach der nächsten Fahrt oder beim Öffnen der App).

### Was es gibt

- Sensoren für Ladestand (mit Quelle und Zeitpunkt), Reichweite (auch je Straßentyp), Außentemperatur, Woche, letzte Fahrt und letzte Ladung.
- Monat und Jahr (Kilometer, geladene Energie, Ladekosten, Ersparnis), benötigter Ladestand und Ladeempfehlung für morgen, Akkuzustand, 12-V-Batterie, nächste Erinnerung, Reifenwechsel.
- Binärsensor „Fahrt wird aufgezeichnet“, Event-Entitäten für neue Fahrten und Ladevorgänge.
- Favoriten-Ladestationen (in der App freigeben, bis zu 20): freie Ladepunkte live, freie Schnelllader, übliche Auslastung, „meist frei ab“, Preis AC/DC.
- Aktion `kwhere.report_charging`, um Ladevorgänge der Wallbox in kWhere zu speichern.
- Blueprints (installiert HACS nicht mit, Import per Klick): [Wallbox-Ladevorgang melden](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-report-charging.yaml), [Laden bis Ziel-Ladestand](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-charge-to-target.yaml) (Ziel auf Wunsch aus „Benötigter Ladestand“), [Erinnerung zum Anstecken](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fwww.kwhere.app%2Fdownloads%2Fhome-assistant%2Fkwhere-integration-plug-in-reminder.yaml).
- Optional ein Wallbox-Energiezähler je Auto für einen geschätzten Ladestand, der beim Laden weiterzählt.

### Datenschutz

Solange der Schlüssel besteht, lädt die App den letzten Stand deiner Autos auf den kWhere-Server: kein Verlauf, keine Standorte. Freigegebene Ladestationen (Kennung und Name) liegen nur dort, solange du sie teilst. Wer den Schlüssel widerruft, löscht ihn. Ohne Server geht es weiter über Webhook und YAML-Paket, siehe [Hilfe](https://www.kwhere.app/hilfe/home-assistant/integration-einrichten/).
