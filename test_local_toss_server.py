import unittest
from unittest.mock import Mock
import local_toss_server as server

class TossTest(unittest.TestCase):
    def setUp(self):
        self.toss = server.Toss({"client_id":"fake", "client_secret":"fake"})

    def test_price_currency_filter(self):
        self.toss.get = Mock(return_value=[
            {"symbol":"AAPL", "lastPrice":"200.10", "timestamp":"t", "currency":"USD"},
            {"symbol":"005930", "lastPrice":"72000", "currency":"KRW"}])
        self.assertEqual(self.toss.prices(["AAPL","005930"]), {"AAPL":{"price":200.10,"timestamp":"t"}})

    def test_candles_inclusive_pagination(self):
        def row(day, value):
            return {"timestamp":day+"T00:00:00-05:00","closePrice":str(value),"currency":"USD"}
        self.toss.get = Mock(side_effect=[
            {"candles":[row("2026-12-24",12),row("2026-12-23",11)],"nextBefore":"2026-12-23T00:00:00-05:00"},
            {"candles":[row("2026-12-23",11),row("2026-12-22",10)],"nextBefore":None}
        ])
        self.assertEqual(self.toss.candles("AAPL", "2026-12-22"), {"2026-12-24":12,"2026-12-23":11,"2026-12-22":10})
        self.assertEqual(self.toss.get.call_args_list[1].args[1]["before"], "2026-12-23T00:00:00-05:00")

    def test_search_catalog_cache(self):
        self.toss.get = Mock(side_effect=[[{"symbol":"AAPL","name":"애플","securityType":"STOCK"}],[],[],[]])
        self.assertEqual(self.toss.search("aap")[0]["symbol"],"AAPL")
        self.assertEqual(self.toss.search("애플")[0]["symbol"],"AAPL")
        self.assertEqual(self.toss.get.call_count,4)

    def test_token_cached(self):
        self.toss.request = Mock(return_value={"access_token":"fake-token","expires_in":86400})
        self.assertEqual(self.toss.access_token(),"fake-token")
        self.assertEqual(self.toss.access_token(),"fake-token")
        self.assertEqual(self.toss.request.call_count,1)

    def test_symbol_validation(self):
        for bad in ["../../orders", "AAPL&foo=1", ""]:
            with self.assertRaises(server.ApiError):
                server.symbol(bad)
        self.assertEqual(server.symbol("brk.b"),"BRK.B")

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
