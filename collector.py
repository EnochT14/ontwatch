import threading
import time

from router import RouterClient, RouterError
from store import Store


class Collector:

    def __init__(self, router, store, interval=30):
        self.router = router
        self.store = store
        self.interval = interval
        self.running = False
        self.last_poll = 0
        self.last_error = ""
        self.started_ts = 0
        self._seen = {}
        self._announced_leave = set()
        self._thread = None

    def start(self):
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False

    def _loop(self):
        while self.running:
            try:
                self._poll()
                self.last_error = ""
            except RouterError as exc:
                self.last_error = str(exc)
            except Exception as exc:
                self.last_error = "%s: %s" % (type(exc).__name__, exc)
            self.last_poll = int(time.time())
            time.sleep(self.interval)

    def _poll(self):
        now = int(time.time())
        wan = self.router.get_wan()
        ssids = self.router.get_ssids()
        traffic = self.router.get_traffic()

        if wan:
            self._track_wan(wan, now)
            self.store.add_wan_state(now, wan)

        prev_traffic = self._last_counters()
        rows = []
        for idx, t in sorted(traffic.items()):
            info = ssids.get(idx, {})
            ssid = info.get("ssid", "SSID%d" % idx)
            band = info.get("band", "")
            prev = prev_traffic.get(idx)
            if prev is None:
                rows.append((now, ssid, band, 0, 0))
            else:
                sent = t["sent"] - prev["sent"]
                recv = t["recv"] - prev["recv"]
                if sent < 0 or recv < 0:
                    self.store.add_event(
                        now,
                        "router_reboot",
                        "traffic counters reset (WLAN %s: %s)" % (idx, ssid),
                    )
                    sent = 0
                    recv = 0
                rows.append((now, ssid, band, sent, recv))
        self.store.add_usage(rows)
        self._counters = traffic

        try:
            devices = self.router.get_devices()
        except RouterError:
            devices = []
        self._track_devices(devices, ssids, now)

    def _last_counters(self):
        if not hasattr(self, "_counters"):
            return {}
        return self._counters

    def _track_wan(self, wan, now):
        prev = self.store.last_wan()
        if prev is None:
            self.store.add_event(now, "wan_online", "WAN connected: %s" % wan["ip"])
            return
        if prev["status"] != wan["status"]:
            kind = "wan_online" if wan["status"] == "Connected" else "wan_offline"
            self.store.add_event(
                now, kind, "WAN %s (was %s)" % (wan["status"], prev["status"])
            )
        if prev["ip"] != wan["ip"] and wan["ip"]:
            self.store.add_event(
                now, "wan_ip_change", "%s -> %s" % (prev["ip"], wan["ip"])
            )
        if prev["session_id"] != wan["session_id"] and wan["session_id"]:
            self.store.add_event(
                now,
                "session_restart",
                "PPPoE session %s -> %s (BRAS %s)"
                % (prev["session_id"], wan["session_id"], wan["bras"]),
            )
        elif prev["uptime"] > wan["uptime"] and prev["uptime"] - wan["uptime"] > 60:
            self.store.add_event(
                now,
                "session_restart",
                "session uptime reset %ss -> %ss" % (prev["uptime"], wan["uptime"]),
            )

    def _track_devices(self, devices, ssids, now):
        by_mac = {}
        for d in devices:
            info = ssids.get(d["wlan_index"], {})
            d["ssid"] = info.get("ssid", "")
            d["band"] = info.get("band", "")
            by_mac[d["mac"]] = d

        for mac, d in by_mac.items():
            if mac not in self._seen:
                self.store.add_event(
                    now,
                    "device_join",
                    "%s (%s) joined %s" % (d["hostname"] or d["mac"], d["ip"], d["ssid"]),
                )
            else:
                prev = self._seen[mac]
                if prev["ssid"] != d["ssid"] and prev["ssid"]:
                    self.store.add_event(
                        now,
                        "device_move",
                        "%s moved %s -> %s"
                        % (d["hostname"] or d["mac"], prev["ssid"], d["ssid"]),
                    )
            d["first_missed"] = 0
            self._seen[mac] = d
            if mac in self._announced_leave:
                self._announced_leave.discard(mac)

        for mac in list(self._seen.keys()):
            d = self._seen[mac]
            if mac in by_mac:
                continue
            if d["first_missed"] == 0:
                d["first_missed"] = now
            elif now - d["first_missed"] > 600 and mac not in self._announced_leave:
                self.store.add_event(
                    now,
                    "device_leave",
                    "%s (%s) left %s" % (d["hostname"] or mac, d["ip"], d["ssid"]),
                )
                self._announced_leave.add(mac)

        present = {d["mac"]: d for d in devices}
        self.store.upsert_devices(list(present.values()), now)