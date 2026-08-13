import json
import os
import time

from flask import Flask, jsonify, send_from_directory

from collector import Collector
from router import RouterClient, RouterError
from store import Store

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, "config.json")) as fh:
    CONFIG = json.load(fh)

ROUTER = CONFIG["router"]
POLL_INTERVAL = int(CONFIG.get("poll_interval", 30))

router = RouterClient(
    host=ROUTER.get("host", "192.168.100.1"),
    username=ROUTER.get("username", "root"),
    password=ROUTER.get("password", ""),
)
store = Store(os.path.join(HERE, "ontwatch.db"))
collector = Collector(router, store, POLL_INTERVAL)

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["JSON_SORT_KEYS"] = False


def _humanize(seconds):
    seconds = int(seconds)
    if seconds < 0:
        return "0s"
    d, r = divmod(seconds, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    if d:
        return "%dd %dh %dm" % (d, h, m)
    if h:
        return "%dh %dm %ds" % (h, m, s)
    return "%dm %ds" % (m, s)


def _local_midnight():
    now = time.localtime()
    return int(time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1)))


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/health")
def api_health():
    return jsonify(
        {
            "collector": "running" if collector.running else "stopped",
            "started": collector.started_ts,
            "last_poll": collector.last_poll,
            "last_error": collector.last_error,
            "poll_interval": POLL_INTERVAL,
        }
    )


@app.route("/api/overview")
def api_overview():
    wan = store.last_wan()
    system = {}
    current = {}
    try:
        wan_now = router.get_wan()
        system = router.get_system()
        current = {
            "status": wan_now["status"],
            "ip": wan_now["ip"],
            "gateway": wan_now["gateway"],
            "dns": wan_now["dns"],
            "bras": wan_now["bras"],
            "mtu": wan_now["mtu"],
            "vlan": wan_now["vlan"],
            "session_uptime": wan_now["uptime"],
            "username": wan_now["username"],
            "mode": wan_now["mode"],
            "nat": wan_now["nat"],
        }
    except RouterError as exc:
        current = {"error": str(exc)}
    if wan:
        current.setdefault("ip", wan["ip"])
        current.setdefault("status", wan["status"])
        current.setdefault("bras", wan["bras"])
    today = store.totals(_local_midnight())
    day = store.totals(int(time.time()) - 86400)
    return jsonify(
        {
            "wan": current,
            "system": system,
            "today": today,
            "last24h": day,
            "last_poll": collector.last_poll,
        }
    )


@app.route("/api/traffic")
def api_traffic():
    hours = int(time.time()) - int(_param_hours()) * 3600
    bucket = 3600 if _param_hours() <= 48 else 86400
    rows = store.traffic(hours, bucket)
    series = {}
    for r in rows:
        series.setdefault(r["ssid"], []).append(r)
    return jsonify({"bucket": bucket, "series": series})


def _param_hours():
    from flask import request

    try:
        return max(1, min(720, int(request.args.get("hours", "24"))))
    except (TypeError, ValueError):
        return 24


@app.route("/api/devices")
def api_devices():
    return jsonify({"devices": store.current_devices(int(time.time()))})


@app.route("/api/events")
def api_events():
    return jsonify({"events": store.events(100)})


@app.route("/api/wan/history")
def api_wan_history():
    since = int(time.time()) - 86400
    return jsonify({"history": store.wan_history(since)})


if __name__ == "__main__":
    collector.started_ts = int(time.time())
    collector.start()
    port = int(CONFIG.get("port", 8090))
    app.run(host="0.0.0.0", port=port, threaded=True)