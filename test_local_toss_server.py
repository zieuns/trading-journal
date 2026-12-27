import unittest
import tempfile
import json
import ssl
import socket
from pathlib import Path
from unittest.mock import Mock, patch
import local_toss_server as server

class TossTest(unittest.TestCase):
    def setUp(self):
        self.toss = server.Toss({"client_id":"fake", "client_secret":"fake"})

    def test_price_currency_filter(self):
        self.toss.get = Mock(return_value=[
            {"symbol":"AAPL", "lastPrice":"200.10", "timestamp":"t", "currency":"USD"},
            {"symbol":"005930", "lastPrice":"72000", "currency":"KRW"},
            {"symbol":"OTHER","lastPrice":"123","currency":"EUR"}])
        self.assertEqual(self.toss.prices(["AAPL","005930","OTHER"]), {"AAPL":{"price":200.10,"timestamp":"t","currency":"USD"},"005930":{"price":72000,"timestamp":None,"currency":"KRW"}})

    def test_candles_inclusive_pagination(self):
        def row(day, value):
            return {"timestamp":day+"T00:00:00-05:00","closePrice":str(value),"currency":"USD"}
        self.toss.get = Mock(side_effect=[
            {"candles":[row("2026-12-24",12),row("2026-12-23",11)],"nextBefore":"2026-12-23T00:00:00-05:00"},
            {"candles":[row("2026-12-23",11),row("2026-12-22",10)],"nextBefore":None}
        ])
        self.assertEqual(self.toss.candles("AAPL", "2026-12-22"), {"2026-12-24":12,"2026-12-23":11,"2026-12-22":10})
        self.assertEqual(self.toss.get.call_args_list[1].args[1]["before"], "2026-12-23T00:00:00-05:00")

    def test_krw_candles(self):
        self.toss.get = Mock(return_value={"candles":[{"timestamp":"2026-12-24T00:00:00+09:00","closePrice":"72000","currency":"KRW"}],"nextBefore":None})
        self.assertEqual(self.toss.candles("005930","2026-12-24","KRW"), {"2026-12-24":72000})
        with self.assertRaises(server.ApiError):
            self.toss.candles("005930","2026-12-24","USD")

    def test_search_catalog_cache(self):
        self.toss.get = Mock(side_effect=[[],[{"symbol":"123456","name":"한국기업","securityType":"STOCK"}],[{"symbol":"AAPL","name":"애플","securityType":"STOCK"}],[],[],[]])
        self.assertEqual(self.toss.search("aap")[0]["symbol"],"AAPL")
        self.assertEqual(self.toss.search("애플")[0]["symbol"],"AAPL")
        self.assertEqual(self.toss.search("한국기업")[0]["market"],"KOSDAQ")
        self.assertEqual(self.toss.get.call_count,6)

    def test_token_cached(self):
        self.toss.request = Mock(return_value={"access_token":"fake-token","expires_in":86400})
        self.assertEqual(self.toss.access_token(),"fake-token")
        self.assertEqual(self.toss.access_token(),"fake-token")
        self.assertEqual(self.toss.request.call_count,1)

    def test_connection_error_types(self):
        self.assertEqual(server.classify_connection_error(ssl.SSLCertVerificationError()).code,"TLS_CERTIFICATE")
        self.assertEqual(server.classify_connection_error(socket.gaierror()).code,"DNS_ERROR")
        self.assertEqual(server.classify_connection_error(TimeoutError()).code,"UPSTREAM_TIMEOUT")

    def test_tls_verification_never_disabled(self):
        context = server.tls_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertTrue(context.get_ca_certs())

    def test_symbol_validation(self):
        for bad in ["../../orders", "AAPL&foo=1", ""]:
            with self.assertRaises(server.ApiError):
                server.symbol(bad)
        self.assertEqual(server.symbol("brk.b"),"BRK.B")

class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_path = Path(self.temp.name) / "private" / "toss.json"
        self.config_patch = patch.object(server, "CONFIG", self.config_path)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

    def test_empty_secret_never_saved(self):
        with patch.object(server, "mac_dialog", side_effect=["tsck_live_fake", ""]), patch.object(server, "verify_config") as verify:
            with self.assertRaises(RuntimeError):
                server.configure()
            self.assertFalse(self.config_path.exists())
            verify.assert_not_called()

    def test_invalid_id_never_prompts_secret(self):
        with patch.object(server, "mac_dialog", return_value="tsck live fake") as dialog:
            with self.assertRaises(RuntimeError):
                server.configure()
            self.assertEqual(dialog.call_count, 1)
            self.assertFalse(self.config_path.exists())

    def test_rejected_credentials_never_saved(self):
        with patch.object(server, "mac_dialog", side_effect=["tsck_live_fake", "fake-secret"]), patch.object(server, "verify_config", side_effect=server.ApiError("AUTH_FAILED",401)):
            with self.assertRaises(server.ApiError):
                server.configure()
            self.assertFalse(self.config_path.exists())

    def test_only_verified_credentials_saved(self):
        fake_client = Mock()
        with patch.object(server, "mac_dialog", side_effect=["tsck_live_fake", "fake-secret"]), patch.object(server, "verify_config", return_value=fake_client):
            self.assertIs(server.configure(), fake_client)
            self.assertTrue(json.loads(self.config_path.read_text())["verified"])
            self.assertEqual(self.config_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(server.config_read()["client_id"], "tsck_live_fake")

    def test_old_unverified_config_ignored(self):
        self.config_path.parent.mkdir()
        self.config_path.write_text(json.dumps({"client_id":"tsck_live_fake","client_secret":"fake-secret"}))
        self.assertIsNone(server.config_read())


class CorsTest(unittest.TestCase):
    def request(self, headers, path="/connect", method="GET"):
        # Test the handler without opening a socket (also works in restricted environments).
        handler = object.__new__(server.Handler)
        handler.headers = headers
        handler.path = path
        handler.toss = Mock()
        handler.toss.prices.return_value = {"AAPL":{"price":123}}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        if method == "OPTIONS":
            handler.do_OPTIONS()
        else:
            handler.do_GET()
        status = handler.send_response.call_args.args[0]
        response_headers = dict(c.args for c in handler.send_header.call_args_list)
        return status, response_headers.get("Access-Control-Allow-Origin")

    def test_only_allowed_origin_and_header(self):
        good = {"Host":"127.0.0.1:18787","Origin":server.ORIGIN,"X-Trading-Journal":"1"}
        self.assertEqual(self.request(good),(200,server.ORIGIN))
        self.assertEqual(self.request(good,method="OPTIONS")[0],204)
        self.assertEqual(self.request({**good,"Origin":"https://evil.example"})[0],403)
        self.assertEqual(self.request({**good,"Host":"evil.example"})[0],403)
        self.assertEqual(self.request({**good,"X-Trading-Journal":""})[0],403)
        self.assertEqual(self.request(good,"/orders")[0],404)

if __name__ == "__main__":
    unittest.main()
