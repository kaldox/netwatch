# NetWatch

[![CI](https://github.com/kaldox/netwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/kaldox/netwatch/actions/workflows/ci.yml)

[Deutsch](README.md) · English

NetWatch monitors an internet connection from a Raspberry Pi, tells provider outages from faults in your own network and turns the results into evidence for the provider.

![Overview with availability, outages, speed, latency and the latest events](docs/screenshots/uebersicht.png)

<p>
  <img src="docs/screenshots/geschwindigkeit.png" width="74%" alt="Speed over the last seven days compared with the contract">
  <img src="docs/screenshots/handy.png" width="23.4%" alt="Overview on a phone">
</p>

The screenshots show made-up data. Dashboard, reports and notifications are in German only.

## Features

- Checks the router, three public IP addresses and name resolution every 5 seconds.
- Classifies faults and stores a traceroute and the device load with each one.
- Measures download and upload against Cloudflare, about 0.6 GB a day at one test every 30 minutes.
- Reads connection status and event log from a FritzBox, on DSL also sync rate, noise margin and attenuation.
- Exports the evidence as PDF with raw data as CSV and keeps a monthly PDF report.
- Reports outages by Telegram or e-mail if you want.

## Installation

You need a Raspberry Pi or another Linux machine that is always on and wired to the router.

```bash
git clone https://github.com/kaldox/netwatch.git
cd netwatch
cp config/config.example.yaml config/config.yaml
nano config/config.yaml      # enter contract values and FritzBox login
```

Start with Docker:

```bash
docker compose up -d --build
```

Or as a systemd service on Debian or Raspberry Pi OS (Bookworm or newer). The script installs to `/opt/netwatch`, where the active `config.yaml` then lives too.

```bash
sudo ./install.sh
```

The dashboard runs at `http://<device-ip>:8080`. It has no login, so keep it inside your home network.

To update, run `git pull`, then `docker compose up -d --build` or `sudo ./update.sh`. Moving from systemd to Docker: [DEPLOY-DOCKER.md](DEPLOY-DOCKER.md) (German).

## Settings

[config.example.yaml](config/config.example.yaml) explains every value. Restart after a change (`docker compose restart` or `sudo systemctl restart netwatch`). The most important ones:

| Setting | Meaning |
|---|---|
| `fritzbox.contract_download_mbps`, `fritzbox.contract_upload_mbps` | Contracted speed, needed for the comparison. |
| `fritzbox.username`, `fritzbox.password` | For event log, noise margin and attenuation. Use a separate FritzBox user, the password is stored in plain text. |
| `fritzbox.enabled` | `false` for other routers. Reachability and speed are still measured. |
| `targets.local` | Extra targets: a fibre router in front of the FritzBox (short failures count as local) or your own DNS server. |
| `speedtest.interval_seconds` | Time between speed tests. The example sets 1800 seconds, without an entry it is 900. |

The FritzBox only returns connection and DSL values if "Allow access for applications" and "Transmit status information over UPnP" are enabled under "Home Network → Network → Network Settings".

## How faults are classified

| Shown as | Condition |
|---|---|
| Lokal (local) | The router does not answer, or it was gone shortly before an outage of 5 minutes at most. |
| ISP-Ausfall (provider) | The router answers, but none of the public IP addresses do. |
| Routing | Only some of the IP addresses answer. |
| DNS | The IP addresses answer, but every name lookup fails. |
| Latenz, Paketverlust (latency, loss) | At least two targets are above 500 ms or above 20 % loss. |

The first four need three measurements in a row. A DNS server on the same device, such as AdGuard or Pi-hole, cannot trigger a provider outage.

## Evidence for the provider

Choose a period in the dashboard under "ISP-Nachweise" and export it, or use the console:

```bash
# Docker, last 14 days
docker compose exec netwatch python -m src.export_cli 14

# systemd
cd /opt/netwatch && sudo -u netwatch venv/bin/python -m src.export_cli 14
```

The files end up in `reports/`. The PDF starts with the conclusion and also names problems on your side, for example a wiring fault reported by the FritzBox. NetWatch is not a calibrated device and gives no legal advice. For a standardised single measurement in Switzerland there is [networktest.ch](https://www.networktest.ch).

## Good to know

- The dashboard shows Swiss time.
- During an outage the dashboard still shows numbers, events and tables. Charts may be missing because Chart.js comes from the internet.
- Raw measurements are kept for 30 days (configurable), device load for 14 and FritzBox values for 90. Events, speed tests and daily statistics are never deleted.
- The measurements are in a normal SQLite file and not protected against later changes.

## Contributing and license

[Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) (German) · [Report a vulnerability](SECURITY.md) · [MIT license](LICENSE)
