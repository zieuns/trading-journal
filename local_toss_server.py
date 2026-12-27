#!/usr/bin/env python3
"""Loopback-only, read-only Toss Securities companion for zieuns/trading-journal."""
import argparse
import datetime as dt
import json
import math
import os
import re
import stat
import subprocess
import ssl
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT = "127.0.0.1", 18787
ORIGIN = "https://zieuns.github.io"
SITE = ORIGIN + "/trading-journal/"
BASE = "https://openapi.tossinvest.com"
CONFIG = Path.home() / ".config" / "trading-journal" / "toss.json"
MARKETS = ("KOSPI", "KOSDAQ", "NASDAQ", "NYSE", "AMEX", "US_ETC")
SYMBOL = re.compile(r"[A-Z0-9.\-]{1,20}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
LOCK = threading.RLock()


class ApiError(Exception):
    def __init__(self, code, status=502):
        super().__init__(code)
        self.code, self.status = code, status


def symbol(value):
    value = value.strip().upper()
    if not SYMBOL.fullmatch(value):
        raise ApiError("INVALID_SYMBOL", 400)
    return value


def config_read():
    if CONFIG.is_symlink() or (CONFIG.exists() and not stat.S_ISREG(CONFIG.stat().st_mode)):
        raise RuntimeError("설정 파일 경로가 올바르지 않습니다.")
    if CONFIG.exists():
        CONFIG.chmod(0o600)
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        if data.get("verified") is True and data.get("client_id") and data.get("client_secret"):
            return data
    return None


def mac_dialog(prompt, default="", hidden=False):
    # Native macOS clipboard is read only when the user clicks Paste or presses a
    # paste shortcut. Credentials are never echoed or put into subprocess arguments.
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        raise RuntimeError("맥OS 입력창을 열 수 없습니다. Python의 tkinter 모듈이 필요합니다.") from None

    result = None
    try:
        root = tk.Tk()
        root.title("Trading Journal · 토스 API")
        root.resizable(False, False)
        root.attributes("-topmost", True)
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=prompt, wraplength=425).pack(anchor="w", pady=(0, 12))
        entry = ttk.Entry(frame, width=48, show="*" if hidden else "")
        entry.pack(fill="x")
        entry.insert(0, default)
        status = tk.StringVar(value="토스 화면에서 값을 복사한 뒤 아래 붙여넣기 버튼을 누르세요.")
        ttk.Label(frame, textvariable=status, wraplength=425).pack(anchor="w", pady=(9, 12))

        def paste(event=None):
            try:
                clipboard = subprocess.run(
                    ["/usr/bin/pbpaste"], capture_output=True, text=True,
                    check=False, timeout=5
                )
                value = clipboard.stdout.strip()
                if clipboard.returncode or not value:
                    status.set("클립보드가 비어 있습니다. 토스 화면에서 먼저 복사해 주세요.")
                    return "break"
                entry.delete(0, "end")
                entry.insert(0, value)
                status.set("붙여넣기 완료. 값을 확인한 뒤 확인 버튼을 누르세요.")
                entry.focus_set()
            except (OSError, subprocess.TimeoutExpired, UnicodeError):
                status.set("붙여넣기에 실패했습니다. 복사 버튼을 다시 누르고 재시도해 주세요.")
            return "break"

        def confirm(event=None):
            nonlocal result
            value = entry.get().strip()
            if not value:
                status.set("입력값이 비어 있습니다. 먼저 붙여넣어 주세요.")
                return "break"
            result = value
            root.quit()
            return "break"

        def cancel(event=None):
            root.quit()
            return "break"

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="붙여넣기", command=paste).pack(side="left")
        ttk.Button(buttons, text="확인", command=confirm).pack(side="right")
        ttk.Button(buttons, text="취소", command=cancel).pack(side="right", padx=8)
        entry.bind("<Command-v>", paste)
        entry.bind("<Control-v>", paste)
        entry.bind("<<Paste>>", paste)
        root.bind("<Return>", confirm)
        root.bind("<Escape>", cancel)
        root.protocol("WM_DELETE_WINDOW", cancel)
        root.update_idletasks()
        x = (root.winfo_screenwidth() - root.winfo_width()) // 2
        y = (root.winfo_screenheight() - root.winfo_height()) // 2
        root.geometry(f"+{max(0, x)}+{max(0, y)}")
        root.lift()
        entry.focus_force()
        entry.selection_range(0, "end")
        try:
            root.mainloop()
        finally:
            root.destroy()
    except tk.TclError:
        raise RuntimeError("맥OS 입력창을 열지 못했습니다. 설정을 저장하지 않았습니다.") from None
    if result is None:
        raise RuntimeError("입력을 취소했습니다. 설정을 저장하지 않았습니다.")
    return result


def verify_config(config):
    toss = Toss(config)
    toss.access_token()
    print("✓ 인증 토큰 발급 성공. 시세 조회 확인 중...", flush=True)
    if not toss.prices(["AAPL"]):
        raise ApiError("NO_PRICE")
    return toss


def configure(client_id_default=""):
    print("별도 맥OS 입력창에서 API 정보를 입력해 주세요.", flush=True)
    client_id = mac_dialog("토스증권 Client ID를 입력하세요.", client_id_default)
    if not re.fullmatch(r"tsck_live_[A-Za-z0-9_-]+", client_id):
        raise RuntimeError("Client ID 형식이 올바르지 않습니다. 공백 없이 tsck_live_ 로 시작하는 전체 값을 입력하세요.")
    secret = mac_dialog("토스증권 Client Secret을 입력하세요. 입력 내용은 별표로 표시됩니다.", hidden=True)
    if not secret:
        raise RuntimeError("Client Secret을 입력하지 않았습니다. 설정을 저장하지 않았습니다.")
    config = {"client_id": client_id, "client_secret": secret, "verified": True}
    print("토스 서버에서 인증 및 시세 조회를 확인 중입니다...", flush=True)
    # Validate before writing any credentials. Invalid input never counts as success.
    toss = verify_config(config)
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG.is_symlink():
        raise RuntimeError("설정 파일이 심볼릭 링크입니다.")
    tmp = CONFIG.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f)
        os.replace(tmp, CONFIG)
    finally:
        if tmp.exists():
            tmp.unlink()
    print("✓ 토스 인증 및 시세 조회 성공! 설정이 맥북에 저장되었습니다.", flush=True)
    return toss


def tls_context():
    """Use verified HTTPS with the platform CA bundle plus certifi when available."""
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    except (ImportError, OSError, ssl.SSLError):
        # On installations without certifi, the OS/Python trust store may be enough.
        pass
    if not context.get_ca_certs():
        raise ApiError("TLS_CA_MISSING")
    return context


def classify_connection_error(reason):
    if isinstance(reason, ssl.SSLCertVerificationError):
        return ApiError("TLS_CERTIFICATE")
    if isinstance(reason, ssl.SSLError):
        return ApiError("TLS_ERROR")
    if isinstance(reason, socket.gaierror):
        return ApiError("DNS_ERROR")
    if isinstance(reason, TimeoutError):
        return ApiError("UPSTREAM_TIMEOUT")
    return ApiError("UPSTREAM_OFFLINE")


class Toss:
    def __init__(self, config):
        self.config = config
        self.token = None
        self.expiry = 0
        self.universe = None
        self.universe_at = 0

    def request(self, path, params=None, form=None, auth=None):
        url = BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json"}
        data = None
        if form:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if auth:
            headers["Authorization"] = "Bearer " + auth
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20, context=tls_context()) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and form:
                raise ApiError("AUTH_FORMAT", 400) from None
            if exc.code == 401:
                raise ApiError("AUTH_FAILED" if form else "TOKEN_EXPIRED", 401) from None
            if exc.code == 403:
                raise ApiError("IP_OR_PERMISSION", 403) from None
            if exc.code == 429:
                raise ApiError("RATE_LIMIT", 429) from None
            if exc.code == 404:
                raise ApiError("TICKER", 404) from None
            raise ApiError("UPSTREAM_HTTP_" + str(exc.code), 502) from None
        except urllib.error.URLError as exc:
            raise classify_connection_error(exc.reason) from None
        except (ssl.SSLError, TimeoutError, socket.gaierror) as exc:
            raise classify_connection_error(exc) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError("UPSTREAM_RESPONSE_FORMAT", 502) from None

    def access_token(self, force=False):
        with LOCK:
            if not force and self.token and time.time() < self.expiry:
                return self.token
            result = self.request("/oauth2/token", form={
                "grant_type": "client_credentials",
                "client_id": self.config["client_id"],
                "client_secret": self.config["client_secret"],
            })
            self.token = result.get("access_token")
            if not self.token:
                raise ApiError("AUTH_FAILED", 401)
            self.expiry = time.time() + max(1, int(result.get("expires_in", 300)) - 60)
            return self.token

    def get(self, path, params):
        token = self.access_token()
        try:
            data = self.request(path, params=params, auth=token)
        except ApiError as exc:
            if exc.code != "TOKEN_EXPIRED":
                raise
            with LOCK:
                token = self.access_token(force=self.token == token)
            data = self.request(path, params=params, auth=token)
        if "result" not in data:
            raise ApiError("FORMAT")
        return data["result"]

    def prices(self, symbols):
        rows = self.get("/api/v1/prices", {"symbols": ",".join(symbols)})
        if not isinstance(rows, list):
            raise ApiError("FORMAT")
        result = {}
        for row in rows:
            currency = row.get("currency")
            if currency not in ("USD", "KRW"):
                continue
            try:
                price = float(row["lastPrice"])
                if price > 0 and math.isfinite(price):
                    result[row["symbol"]] = {"price": price, "timestamp": row.get("timestamp"), "currency": currency}
            except (KeyError, TypeError, ValueError):
                continue
        return result

    def candles(self, ticker, start, currency="USD"):
        prices, seen = {}, set()
        before = None
        # Inclusive pagination may repeat the boundary candle.
        for _ in range(30):
            params = {"symbol": ticker, "interval": "1d", "count": 200, "adjusted": "true"}
            if before:
                params["before"] = before
            page = self.get("/api/v1/candles", params)
            if not isinstance(page, dict) or not isinstance(page.get("candles"), list):
                raise ApiError("FORMAT")
            candles = page["candles"]
            if not candles:
                break
            page_dates = []
            for candle in candles:
                day = str(candle.get("timestamp", ""))[:10]
                if not DATE.fullmatch(day):
                    continue
                page_dates.append(day)
                if candle.get("currency") == currency:
                    try:
                        value = float(candle["closePrice"])
                        if value > 0 and math.isfinite(value):
                            prices[day] = value
                    except (KeyError, TypeError, ValueError):
                        continue
            if page_dates and min(page_dates) <= start:
                break
            before = page.get("nextBefore")
            if not before or before in seen:
                break
            seen.add(before)
        else:
            raise ApiError("HISTORY_TOO_LONG", 400)
        if not prices:
            raise ApiError("TICKER", 404)
        return prices

    def search(self, query):
        query = query.casefold().strip()
        if not query or len(query) > 100:
            return []
        # Cache catalog daily; search locally rather than request on every keystroke.
        with LOCK:
            if self.universe is None or time.time() - self.universe_at > 86400:
                rows = []
                for market in MARKETS:
                    items = self.get("/api/v1/stocks/all", {"market": market, "status": "ACTIVE"})
                    if not isinstance(items, list):
                        raise ApiError("FORMAT")
                    for item in items:
                        row = {k: item.get(k) for k in ("symbol", "name", "securityType")}
                        if row["symbol"] and row["name"]:
                            row["market"] = market
                            rows.append(row)
                self.universe = rows
                self.universe_at = time.time()
            def score(row):
                sym, name = row["symbol"].casefold(), row["name"].casefold()
                if sym == query: return 0
                if sym.startswith(query): return 1
                if name.startswith(query): return 2
                if query in sym or query in name: return 3
                return 9
            ranked = sorted(self.universe, key=score)
            return [row for row in ranked if score(row) < 9][:8]


class Handler(BaseHTTPRequestHandler):
    toss = None

    def log_message(self, *_):
        pass  # No tokens, symbols or user data in access logs.

    def allowed(self):
        return (self.headers.get("Host") == f"{HOST}:{PORT}" and
                self.headers.get("Origin") == ORIGIN)

    def respond(self, status, payload=None):
        body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        if self.allowed():
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "X-Trading-Journal")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_OPTIONS(self):
        self.respond(204 if self.allowed() else 403)

    def do_GET(self):
        # Loopback + exact Host and Origin + non-simple request header.
        # No generic proxy, trade/portfolio endpoints or secret retrieval.
        if not self.allowed() or self.headers.get("X-Trading-Journal") != "1":
            return self.respond(403, {"error": "FORBIDDEN"})
        req = urllib.parse.urlsplit(self.path)
        params = urllib.parse.parse_qs(req.query)
        one = lambda key, default="": params.get(key, [default])[0]
        try:
            if req.path == "/connect":
                if not self.toss.prices(["AAPL"]):
                    raise ApiError("NO_PRICE")
                result = {"connected": True}
            elif req.path == "/prices":
                symbols = list(dict.fromkeys(symbol(x) for x in one("symbols").split(",")))
                if len(symbols) > 200:
                    raise ApiError("TOO_MANY_SYMBOLS", 400)
                result = self.toss.prices(symbols)
            elif req.path == "/candles":
                start = one("start")
                if not DATE.fullmatch(start):
                    raise ApiError("INVALID_DATE", 400)
                try:
                    dt.date.fromisoformat(start)
                except ValueError:
                    raise ApiError("INVALID_DATE", 400) from None
                currency = one("currency", "USD")
                if currency not in ("USD", "KRW"):
                    raise ApiError("INVALID_CURRENCY", 400)
                result = self.toss.candles(symbol(one("symbol")), start, currency)
            elif req.path == "/search":
                result = self.toss.search(one("q"))
            else:
                raise ApiError("NOT_FOUND", 404)
            self.respond(200, {"result": result})
        except ApiError as exc:
            self.respond(exc.status, {"error": exc.code})
        except Exception:
            self.respond(500, {"error": "SERVER_ERROR"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configure", action="store_true", help="re-enter Toss API credentials")
    parser.add_argument("--client-id", default="", help="optional Client ID to prefill in the setup dialog (not the secret)")
    parser.add_argument("--background", action="store_true", help="run without interactive setup for macOS LaunchAgent")
    args = parser.parse_args()
    if args.background and (args.configure or args.client_id):
        parser.error("--background cannot be combined with interactive setup")
    try:
        config = None if args.configure else config_read()
        if args.background and not config:
            print("인증 설정이 없습니다. 먼저 --configure로 직접 인증을 완료해 주세요.", flush=True)
            return
        Handler.toss = Toss(config) if config else configure(args.client_id)
        with ThreadingHTTPServer((HOST, PORT), Handler) as server:
            server.daemon_threads = True
            print(f"Trading Journal 서버 실행 중: http://{HOST}:{PORT}")
            print(f"Chrome에서 {SITE} 접속 후 ‘토스 연결’을 누르세요.")
            print("종료: Ctrl+C")
            server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버 종료.")
    except ApiError as exc:
        messages = {
            "AUTH_FORMAT": "토스 API 인증 요청이 거부되었습니다. Client ID와 Client Secret을 확인하세요.",
            "AUTH_FAILED": "토스 인증 실패. Client ID와 Client Secret을 확인하세요.",
            "IP_OR_PERMISSION": "토스 API 허용 IP 또는 시세 조회 권한을 확인하세요.",
            "RATE_LIMIT": "토스 API 호출 제한입니다. 잠시 후 다시 시도하세요.",
            "NO_PRICE": "인증 후 시세 조회에 실패했습니다.",
            "UPSTREAM_OFFLINE": "토스 API 연결에 실패했습니다. 인터넷 또는 방화벽을 확인하세요.",
            "TLS_CA_MISSING": "Python의 SSL 신뢰 인증서가 없습니다. Python Install Certificates.command를 실행해 주세요.",
            "TLS_CERTIFICATE": "토스 서버의 SSL 인증서 검증에 실패했습니다. 인증서 설정을 확인하세요.",
            "TLS_ERROR": "토스 서버와 SSL 연결을 수립하지 못했습니다.",
            "DNS_ERROR": "토스 API 서버의 주소를 확인하지 못했습니다(DNS). 네트워크 연결을 확인하세요.",
            "UPSTREAM_TIMEOUT": "토스 API 서버의 응답 시간이 초과됐습니다.",
            "UPSTREAM_RESPONSE_FORMAT": "토스 API 응답이 예상한 JSON 형식이 아닙니다.",
        }
        print("실행 실패: " + messages.get(exc.code, exc.code) + " (새 설정 저장 안 됨)", file=sys.stderr)
        sys.exit(1)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"실행 실패: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
