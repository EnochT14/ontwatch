import sqlite3
import threading
import time


class Store:

    def __init__(self, path):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS usage (
                    ts INTEGER NOT NULL,
                    ssid TEXT NOT NULL,
                    band TEXT NOT NULL,
                    sent INTEGER NOT NULL,
                    recv INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage(ts);
                CREATE TABLE IF NOT EXISTS wan_state (
                    ts INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    ip TEXT NOT NULL,
                    gateway TEXT NOT NULL,
                    bras TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    uptime INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS devices (
                    mac TEXT PRIMARY KEY,
                    hostname TEXT,
                    ip TEXT,
                    ssid TEXT,
                    band TEXT,
                    rx INTEGER,
                    tx INTEGER,
                    rssi INTEGER,
                    mode TEXT,
                    first_seen INTEGER NOT NULL,
                    last_seen INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    detail TEXT NOT NULL
                );
                """
            )
            self.conn.commit()

    def add_usage(self, rows):
        with self.lock:
            self.conn.executemany(
                "INSERT INTO usage (ts, ssid, band, sent, recv) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            self.conn.commit()

    def add_wan_state(self, ts, wan):
        with self.lock:
            self.conn.execute(
                "INSERT INTO wan_state (ts, status, ip, gateway, bras, session_id, uptime) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    ts,
                    wan.get("status", ""),
                    wan.get("ip", ""),
                    wan.get("gateway", ""),
                    wan.get("bras", ""),
                    wan.get("session_id", ""),
                    wan.get("uptime", 0),
                ),
            )
            self.conn.commit()

    def last_wan(self):
        with self.lock:
            cur = self.conn.execute(
                "SELECT ts, status, ip, gateway, bras, session_id, uptime "
                "FROM wan_state ORDER BY ts DESC LIMIT 1"
            )
            row = cur.fetchone()
        if not row:
            return None
        return {
            "ts": row[0],
            "status": row[1],
            "ip": row[2],
            "gateway": row[3],
            "bras": row[4],
            "session_id": row[5],
            "uptime": row[6],
        }

    def add_event(self, ts, kind, detail):
        with self.lock:
            self.conn.execute(
                "INSERT INTO events (ts, kind, detail) VALUES (?, ?, ?)",
                (ts, kind, detail),
            )
            self.conn.commit()

    def last_event_ts(self):
        with self.lock:
            row = self.conn.execute(
                "SELECT MAX(ts) FROM events"
            ).fetchone()
        return row[0] if row else 0

    def upsert_devices(self, devices, ts):
        with self.lock:
            for d in devices:
                self.conn.execute(
                    "INSERT INTO devices (mac, hostname, ip, ssid, band, rx, tx, rssi, mode, first_seen, last_seen) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(mac) DO UPDATE SET "
                    "hostname=excluded.hostname, ip=excluded.ip, ssid=excluded.ssid, "
                    "band=excluded.band, rx=excluded.rx, tx=excluded.tx, rssi=excluded.rssi, "
                    "mode=excluded.mode, last_seen=excluded.last_seen",
                    (
                        d["mac"],
                        d.get("hostname", ""),
                        d.get("ip", ""),
                        d.get("ssid", ""),
                        d.get("band", ""),
                        d.get("rx_rate", 0),
                        d.get("tx_rate", 0),
                        d.get("rssi", 0),
                        d.get("mode", ""),
                        ts,
                        ts,
                    ),
                )
            self.conn.commit()

    def current_devices(self, now, window=900):
        with self.lock:
            cur = self.conn.execute(
                "SELECT mac, hostname, ip, ssid, band, rx, tx, rssi, mode, first_seen, last_seen "
                "FROM devices WHERE last_seen >= ? ORDER BY band, hostname",
                (now - window,),
            )
            rows = cur.fetchall()
        cols = [
            "mac", "hostname", "ip", "ssid", "band", "rx", "tx",
            "rssi", "mode", "first_seen", "last_seen",
        ]
        return [dict(zip(cols, r)) for r in rows]

    def traffic(self, since, bucket=3600):
        with self.lock:
            cur = self.conn.execute(
                "SELECT (ts / ?) * ? AS bucket, ssid, SUM(sent), SUM(recv) "
                "FROM usage WHERE ts >= ? GROUP BY bucket, ssid ORDER BY bucket",
                (bucket, bucket, since),
            )
            rows = cur.fetchall()
        return [{"ts": r[0], "ssid": r[1], "sent": r[2], "recv": r[3]} for r in rows]

    def totals(self, since):
        with self.lock:
            cur = self.conn.execute(
                "SELECT ssid, SUM(sent), SUM(recv) FROM usage "
                "WHERE ts >= ? GROUP BY ssid",
                (since,),
            )
            rows = cur.fetchall()
        return [{"ssid": r[0], "sent": r[1], "recv": r[2]} for r in rows]

    def wan_history(self, since):
        with self.lock:
            cur = self.conn.execute(
                "SELECT ts, status, ip, gateway, bras, session_id, uptime "
                "FROM wan_state WHERE ts >= ? ORDER BY ts",
                (since,),
            )
            rows = cur.fetchall()
        cols = ["ts", "status", "ip", "gateway", "bras", "session_id", "uptime"]
        return [dict(zip(cols, r)) for r in rows]

    def events(self, limit=50):
        with self.lock:
            cur = self.conn.execute(
                "SELECT ts, kind, detail FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = cur.fetchall()
        return [{"ts": r[0], "kind": r[1], "detail": r[2]} for r in rows]