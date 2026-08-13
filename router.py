import base64
import http.cookiejar
import re
import urllib.request


class RouterError(Exception):
    pass


class RouterClient:

    def __init__(self, host="192.168.100.1", username="root", password=""):
        self.base = "http://%s" % host
        self.username = username
        self.password = password
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj)
        )
        self.opener.addheaders = [
            ("User-Agent", "Mozilla/5.0"),
            ("Referer", self.base + "/login.asp"),
        ]

    def _fetch(self, path):
        try:
            with self.opener.open(self.base + path, timeout=10) as resp:
                return resp.read().decode("utf-8", "replace").lstrip("\ufeff")
        except Exception as exc:
            raise RouterError(str(exc))

    def _is_login_redirect(self, body):
        return "top.location.replace" in body[:600] or "Waiting..." in body[:600]

    def login(self):
        token = self._fetch("/asp/GetRandCount.asp").strip()
        pw = base64.b64encode(self.password.encode("utf-8")).decode("ascii")
        data = (
            "UserName=%s&PassWord=%s&Language=english&x.X_HW_Token=%s"
            % (self.username, pw, token)
        )
        req = urllib.request.Request(
            self.base + "/login.cgi", data=data.encode("ascii"), method="POST"
        )
        with self.opener.open(req, timeout=10) as resp:
            resp.read()

    def get(self, path):
        body = self._fetch(path)
        if self._is_login_redirect(body):
            self.login()
            body = self._fetch(path)
        return body

    @staticmethod
    def _split_args(s):
        parts = []
        depth = 0
        cur = []
        for ch in s:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if ch == "," and depth == 0:
                parts.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
        parts.append("".join(cur))
        return parts

    @staticmethod
    def _unescape(s):
        s = s.strip()
        if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            s = s[1:-1]
        return re.sub(
            r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s
        )

    @staticmethod
    def _ints(*values):
        out = []
        for v in values:
            try:
                out.append(int(v))
            except (TypeError, ValueError):
                out.append(0)
        return out

    def get_wan(self):
        body = self.get("/html/bbsp/common/wan_list_cache_wan.asp")
        m = re.search(r"new WanPPP\((.*?)\),null\)", body, re.S)
        if not m:
            return None
        args = [self._unescape(a) for a in self._split_args(m.group(1))]
        wan = {
            "name": args[8],
            "status": args[5],
            "connection_status": args[12],
            "mode": args[13],
            "ip": args[14],
            "gateway": args[15],
            "nat": args[16],
            "dns": args[18],
            "username": args[19],
            "dial_mode": args[21],
            "vlan": args[23],
            "mtu": args[37],
            "bras": args[38],
            "uptime": args[40],
            "session_id": args[43],
            "mac": args[4],
            "last_error": args[6],
        }
        wan["vlan"] = self._ints(wan["vlan"])[0]
        wan["mtu"] = self._ints(wan["mtu"])[0]
        wan["uptime"] = self._ints(wan["uptime"])[0]
        return wan

    def get_ssids(self):
        body = self.get("/html/amp/common/wlan_list.asp")
        out = {}
        for m in re.finditer(r"new stWlanInfo\((.*?)\)", body, re.S):
            args = [self._unescape(a) for a in self._split_args(m.group(1))]
            mm = re.search(r"WLANConfiguration\.(\d+)", args[0])
            if not mm:
                continue
            out[int(mm.group(1))] = {
                "ssid": args[2],
                "band": args[5],
            }
        return out

    def get_traffic(self):
        body = self.get("/html/amp/wlaninfo/wlaninfo.asp")
        out = {}
        for m in re.finditer(r"new stPacketInfo\((.*?)\)", body, re.S):
            args = [self._unescape(a) for a in self._split_args(m.group(1))]
            mm = re.search(r"WLANConfiguration\.(\d+)", args[0])
            if not mm:
                continue
            sent, _ps, recv, _pr = self._ints(args[1], args[2], args[3], args[4])
            out[int(mm.group(1))] = {"sent": sent, "recv": recv}
        return out

    def get_devices(self):
        body = self.get("/html/amp/wlaninfo/getassociateddeviceinfo.asp")
        out = []
        for m in re.finditer(r"new stAssociatedDevice\((.*?)\)", body, re.S):
            args = [self._unescape(a) for a in self._split_args(m.group(1))]
            mm = re.search(r"WLANConfiguration\.(\d+)", args[0])
            if not mm:
                continue
            (
                uptime,
                rx,
                tx,
                rssi,
                noise,
                snr,
                quality,
            ) = self._ints(args[2], args[3], args[4], args[5], args[6], args[7], args[8])
            out.append(
                {
                    "wlan_index": int(mm.group(1)),
                    "mac": args[1].upper(),
                    "uptime": uptime,
                    "rx_rate": rx,
                    "tx_rate": tx,
                    "rssi": rssi,
                    "noise": noise,
                    "snr": snr,
                    "signal_quality": quality,
                    "mode": args[9],
                    "ip": args[13],
                    "hostname": args[14],
                    "antenna": args[15],
                }
            )
        return out

    def get_system(self):
        body = self.get("/html/ssmp/deviceinfo/deviceinfo.asp")
        m = re.search(r"var dev_uptime = '(\d+)'", body)
        cpu = re.search(r"var cpuUsed = '([^']*)'", body)
        mem = re.search(r"var memUsed = '([^']*)'", body)
        return {
            "uptime": int(m.group(1)) if m else 0,
            "cpu_used": cpu.group(1) if cpu else "",
            "mem_used": mem.group(1) if mem else "",
        }