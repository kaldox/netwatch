# NetWatch

[![CI](https://github.com/kaldox/netwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/kaldox/netwatch/actions/workflows/ci.yml)

Deutsch · [English](README.en.md)

NetWatch überwacht auf einem Raspberry Pi die Internetverbindung, unterscheidet Ausfälle des Providers von Störungen im eigenen Netz und erstellt daraus Nachweise für den Provider.

![Übersicht mit Verfügbarkeit, Ausfällen, Geschwindigkeit, Latenz und den letzten Ereignissen](docs/screenshots/uebersicht.png)

<p>
  <img src="docs/screenshots/geschwindigkeit.png" width="74%" alt="Geschwindigkeit der letzten sieben Tage im Vergleich zum Vertrag">
  <img src="docs/screenshots/handy.png" width="23.4%" alt="Übersicht auf dem Handy">
</p>

Die Bilder zeigen erfundene Daten. Dashboard, Berichte und Meldungen gibt es nur auf Deutsch.

## Funktionen

- Prüft alle 5 Sekunden den Router, drei öffentliche IP-Adressen und die Namensauflösung.
- Ordnet Störungen ein und speichert zu jeder ein Traceroute und die Auslastung des Messgeräts.
- Misst Down- und Upload gegen Cloudflare, bei einem Test alle 30 Minuten rund 0,6 GB am Tag.
- Liest aus einer FritzBox Verbindungsstatus und Ereignisprotokoll, bei DSL auch Sync-Rate, Störabstand und Dämpfung.
- Exportiert den Nachweis als PDF mit Rohdaten als CSV und führt einen monatlichen PDF-Bericht.
- Meldet Ausfälle auf Wunsch per Telegram oder E-Mail.

## Installation

Du brauchst einen Raspberry Pi oder einen anderen Linux-Rechner, der durchläuft und per Netzwerkkabel am Router hängt.

```bash
git clone https://github.com/kaldox/netwatch.git
cd netwatch
cp config/config.example.yaml config/config.yaml
nano config/config.yaml      # Vertragswerte und FritzBox-Zugang eintragen
```

Start mit Docker:

```bash
docker compose up -d --build
```

Oder als systemd-Dienst auf Debian oder Raspberry Pi OS (ab Bookworm). Das Skript installiert nach `/opt/netwatch`, dort liegt danach auch die gültige `config.yaml`.

```bash
sudo ./install.sh
```

Das Dashboard läuft auf `http://<IP-des-Geräts>:8080`. Es hat keine Anmeldung, lass es nur im Heimnetz laufen.

Zum Aktualisieren `git pull`, dann `docker compose up -d --build` oder `sudo ./update.sh`. Umstieg von systemd auf Docker: [DEPLOY-DOCKER.md](DEPLOY-DOCKER.md).

## Einstellungen

[config.example.yaml](config/config.example.yaml) erklärt alle Werte. Nach einer Änderung neu starten (`docker compose restart` oder `sudo systemctl restart netwatch`). Die wichtigsten:

| Einstellung | Bedeutung |
|---|---|
| `fritzbox.contract_download_mbps`, `fritzbox.contract_upload_mbps` | Geschwindigkeit laut Vertrag, nötig für den Vergleich. |
| `fritzbox.username`, `fritzbox.password` | Für Ereignisprotokoll, Störabstand und Dämpfung. Nimm einen eigenen FritzBox-Benutzer, das Passwort steht im Klartext in der Datei. |
| `fritzbox.enabled` | `false` bei anderen Routern. Erreichbarkeit und Geschwindigkeit werden trotzdem gemessen. |
| `targets.local` | Zusätzliche Ziele: ein Glasfaser-Router vor der FritzBox (kurze Ausfälle zählen als lokal) oder ein eigener DNS-Server. |
| `speedtest.interval_seconds` | Abstand der Speedtests. Die Vorlage setzt 1800 Sekunden, ohne Eintrag gelten 900. |

Verbindungs- und DSL-Werte gibt die FritzBox nur heraus, wenn unter „Heimnetz → Netzwerk → Netzwerkeinstellungen“ die Optionen „Zugriff für Anwendungen zulassen“ und „Statusinformationen über UPnP übertragen“ eingeschaltet sind.

## Einordnung der Störungen

| Anzeige | Bedingung |
|---|---|
| Lokal | Der Router antwortet nicht, oder er war kurz vor einem Ausfall von höchstens 5 Minuten weg. |
| ISP-Ausfall | Der Router antwortet, aber keine der öffentlichen IP-Adressen. |
| Routing | Nur ein Teil der IP-Adressen antwortet. |
| DNS | Die IP-Adressen antworten, aber alle Namensabfragen scheitern. |
| Latenz, Paketverlust | Mindestens zwei Ziele liegen über 500 ms oder über 20 % Verlust. |

Die ersten vier zählen erst nach drei Messungen in Folge. Ein DNS-Server auf demselben Gerät, etwa AdGuard oder Pi-hole, kann keinen ISP-Ausfall auslösen.

## Nachweis für den Provider

Im Dashboard unter „ISP-Nachweise“ den Zeitraum wählen und exportieren, oder in der Konsole:

```bash
# Docker, letzte 14 Tage
docker compose exec netwatch python -m src.export_cli 14

# systemd
cd /opt/netwatch && sudo -u netwatch venv/bin/python -m src.export_cli 14
```

Die Dateien liegen danach in `reports/`. Das PDF beginnt mit dem Fazit und nennt auch Probleme auf deiner Seite, zum Beispiel einen Verkabelungsfehler, den die FritzBox meldet. NetWatch ist kein geeichtes Messgerät und keine Rechtsberatung. Für eine genormte Einzelmessung gibt es in der Schweiz [networktest.ch](https://www.networktest.ch).

## Gut zu wissen

- Das Dashboard zeigt Schweizer Zeit.
- Während eines Ausfalls zeigt das Dashboard weiter Zahlen, Ereignisse und Tabellen. Diagramme können fehlen, weil Chart.js aus dem Internet kommt.
- Rohmesswerte bleiben 30 Tage (einstellbar), die Auslastung 14 und FritzBox-Werte 90 Tage. Ereignisse, Speedtests und Tagesstatistik werden nie gelöscht.
- Die Messdaten liegen in einer normalen SQLite-Datei und sind nicht gegen nachträgliche Änderungen geschützt.

## Mitmachen und Lizenz

[Mitmachen](CONTRIBUTING.md) · [Änderungen](CHANGELOG.md) · [Sicherheitslücken melden](SECURITY.md) · [MIT-Lizenz](LICENSE)
