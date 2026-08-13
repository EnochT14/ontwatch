# ONTWatch

A self-hosted dashboard that watches your Huawei HG8145X6 (GPON ONT) directly — WAN status, PPPoE session telemetry, per-SSID traffic tracking, connected devices, and a full event log — all served from a beautiful single-page UI.

Built and verified against the MTN Ghana build of the HG8145X6-10 (`V5R022C00` series, `customizeDes=GNMTNNCE`). It talks to the router's built-in (undocumented) web API over the LAN — no SNMP, no TR-069, no root shell required.

## Features

- **WAN / PPPoE telemetry** — public IP (with copy), gateway, DNS, BRAS name, VLAN, MTU, session uptime, session ID, dial mode
- **Per-SSID traffic tracking** — cumulative byte counters are polled every 30s, deltas are stored in SQLite and charted (24h / 7d / 30d)
- **Connected devices** — live view of every WiFi client: hostname, MAC, IP, SSID, band, negotiated link rate (Rx/Tx), RSSI signal bars, 802.11 mode
- **Event log** — WAN up/down, IP changes, PPPoE session restarts, router reboots (counter resets), device join/leave/move
- **System stats** — router CPU / memory usage and uptime, straight from the ONT's web page
- **Zero dependencies beyond Flask** — the router client uses only the Python standard library
- **Custom-designed single-page UI** — fiber-optics visual identity (see [Design](#design)), Chart.js, auto-refresh every 30s, no build step

## How it works

The router exposes its data through the same HTTP endpoints its own admin pages use. ONTWatch:

1. Logs in once (`/asp/GetRandCount.asp` token + `/login.cgi` POST) and keeps a cookie session
2. Polls the documented-in-code endpoints every `poll_interval` seconds
3. Stores per-SSID traffic deltas, WAN snapshots, device states, and events in SQLite
4. Serves a dashboard + JSON API over HTTP

### Verified endpoints

| Endpoint | Data |
|---|---|
| `/html/bbsp/common/wan_list_cache_wan.asp` | WAN/PPPoE connection (IP, BRAS, VLAN, MTU, session) |
| `/html/amp/common/wlan_list.asp` | SSID → band mapping |
| `/html/amp/wlaninfo/wlaninfo.asp` | Per-SSID cumulative byte/packet counters |
| `/html/amp/wlaninfo/getassociateddeviceinfo.asp` | Associated WiFi clients (rates, RSSI, mode) |
| `/html/ssmp/deviceinfo/deviceinfo.asp` | CPU, memory, device uptime |

The client handles session expiry (the router redirects to a login page when the session dies) by re-authenticating transparently, and handles counter resets (reboots) by restarting the baseline and logging an event.

## Requirements

- Python 3.10+
- A Huawei HG8145X6 (or similar Huawei ONT with the same endpoints)
- The router web admin password

## Setup

```bash
git clone <repo>
cd ontwatch
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.example.json config.json
# edit config.json with your router credentials
venv/bin/python app.py
```

Open http://<server-ip>:8090

### Running as a systemd service

```bash
sudo cp ontwatch.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ontwatch
```

(adjust `User=` and paths in the unit file to match your setup)

## Configuration

| Key | Default | Description |
|---|---|---|
| `router.host` | `192.168.100.1` | Router management IP |
| `router.username` | `root` | Router admin username |
| `router.password` | — | Router admin password (never commit `config.json`!) |
| `port` | `8090` | Web UI / API port |
| `poll_interval` | `30` | Poll interval in seconds |

## API

| Endpoint | Description |
|---|---|
| `GET /api/health` | Collector status, last poll time, last error |
| `GET /api/overview` | Live WAN + system + totals (today / last 24h) |
| `GET /api/traffic?hours=24` | Per-SSID traffic series (hourly or daily buckets) |
| `GET /api/devices` | Currently connected devices |
| `GET /api/events` | Event log (last 100) |
| `GET /api/wan/history` | WAN state history (last 24h) |

## Data notes & caveats

- The per-SSID counters are **LAN-side**: they count everything that moves over that WiFi network (including local device-to-device traffic), and **wired traffic is not included**. They are useful as a usage *trend*, not a billing-grade meter — MTN's own data counters live in their billing systems.
- The traffic counters **reset on router reboot** — ONTWatch detects this and logs a `router_reboot` event instead of recording a bogus negative spike.
- The router session expires after ~10 minutes of inactivity; the client re-authenticates automatically.

## Security

- Router credentials live in `config.json`, which is gitignored. `config.example.json` is safe to commit.
- The dashboard binds to `0.0.0.0` on your LAN. It has no authentication — for a home network that's usually fine, but if you expose it beyond your LAN, put it behind something with auth (nginx + basic auth, Tailscale, etc.).

## Design

The UI is designed around the subject itself: a fiber line in a dark room. The palette is drawn from glass and light — near-black ink (`#07090D`), glass panels (`#121820`), and a single amber signal light (`#FFB454`). Type pairs Cabinet Grotesk (display numerals), Satoshi (body), and Fragment Mono (instrument readouts and data).

- **The hero is the fiber** — a glass strand with a traveling light pulse. The pulse stops and dims when the WAN drops.
- **Download / upload readouts** are the first thing you see — large instrument numerals with a period toggle (24h / 7d / 30d) that also drives the chart.
- **The transfer chart** is drawn as a light stream: an amber glow area (download) with a white line (upload) over it, hourly or daily buckets.
- **SSID share bar** under the chart shows each network's portion of traffic for the selected period.
- **Hover any network name** (device table or legend) for a popup with that network's download, upload, total, and share of traffic.
- Motion honors `prefers-reduced-motion`; the light pulse is the only ambient animation.

## License

MIT