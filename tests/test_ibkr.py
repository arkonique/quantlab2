import hashlib
import json
import ssl
import unittest
from unittest.mock import MagicMock,patch

from quantlab import ibkr
from quantlab.connectors import ConnectorError


def response(payload):return payload,json.dumps(payload),"a"*64


class IBKRTests(unittest.TestCase):
    def test_contract_lookup_preserves_multiple_listings(self):
        raw={"IBM":[{"name":"International Business Machines","assetClass":"STK","contracts":[
            {"conid":8314,"exchange":"NYSE","isUS":True},{"conid":1411277,"exchange":"IBIS","isUS":False}]}]}
        with patch.object(ibkr,"_request_json",return_value=response(raw)) as request:
            result=ibkr.fetch({"mode":"contracts","symbols":["IBM"]},{"port":"5000"})
        self.assertEqual([r["conid"] for r in result["records"]],[8314,1411277])
        self.assertEqual(result["source_id"],"ibkr_gateway")
        self.assertEqual(request.call_args.args[0],"/v1/api/trsrv/stocks")
        self.assertTrue(all(r["available_at"] is None for r in result["records"]))

    def test_snapshot_quote_time_and_delayed_frozen_markers(self):
        raw=[{"conid":8314,"55":"IBM","31":"C123.45","84":"123.40","86":"123.50","88":"1,300",
              "6509":"YpB","_updated":1712596911593}]
        with patch.object(ibkr,"_request_json",return_value=response(raw)):
            result=ibkr.fetch({"mode":"snapshot","conids":[8314]})
        quote=result["records"][0]
        self.assertEqual(quote["event_time"],"2024-04-08T17:21:51.593000+00:00")
        self.assertTrue(quote["delayed"])
        self.assertTrue(quote["frozen"])
        self.assertFalse(quote["realtime_reported"])
        self.assertIsNone(quote["last_price"])
        self.assertEqual(quote["quote_fields"]["31"],"C123.45")
        self.assertEqual(quote["bid_size"],1300)
        self.assertNotIn("close",quote)
        self.assertEqual(result["request"]["params"]["regsnapshot"],"false")
        self.assertFalse({"73","74","75","76","77","78","79","80","7920","7921"}&set(result["request"]["params"]["fields"].split(",")))

    def test_preflight_has_no_fabricated_timestamp_or_price(self):
        with patch.object(ibkr,"_request_json",return_value=response([{"conid":8314,"conidEx":"8314"}])):
            quote=ibkr.fetch({"mode":"snapshot","conids":[8314]})["records"][0]
        self.assertTrue(quote["incomplete"])
        self.assertTrue(quote["timestamp_missing"])
        self.assertIsNone(quote["event_time"])
        self.assertIsNone(quote["available_at"])
        self.assertIsNone(quote["last_price"])

    def test_history_keeps_provider_volume_and_delay_units(self):
        raw={"symbol":"IBM","volumeFactor":100,"barLength":86400,"mktDataDelay":15,"mdAvailability":"D",
             "data":[{"t":1712596911593,"o":123,"h":125,"l":122,"c":124,"v":50}]}
        with patch.object(ibkr,"_request_json",return_value=response(raw)) as request:
            result=ibkr.fetch({"mode":"history","conid":8314,"period":"1m","bar":"1d"})
        bar=result["records"][0]
        self.assertEqual(bar["close"],124)
        self.assertEqual(bar["volume_raw"],50)
        self.assertEqual(bar["volume_factor"],100)
        self.assertEqual(bar["market_data_delay_raw"],15)
        self.assertIsNone(bar["available_at"])
        self.assertTrue(request.call_args.kwargs["history"])
        self.assertEqual(request.call_args.args[1]["source"],"Last")

    def test_bad_history_cannot_enter_dataset(self):
        for bar in [{"o":1,"h":2,"l":0,"c":1},{"t":1712596911593,"o":3,"h":2,"l":0,"c":1}]:
            with patch.object(ibkr,"_request_json",return_value=response({"data":[bar]})),self.assertRaises(ConnectorError):
                ibkr.fetch({"mode":"history","conid":8314})

    def test_endpoint_credentials_and_paid_snapshot_parameters_rejected(self):
        cases=[({"mode":"snapshot","conids":[8314],"regsnapshot":True},{}),
               ({"mode":"orders"},{}),({"mode":[]},{}),({"symbols":["IBM\r\n"]},{}),
               ({"mode":"history","conid":True},{}),({"symbols":["IBM"]},{"url":"https://example.com"}),
               ({"symbols":["IBM"]},{"username":"alice"}),({"symbols":["IBM"]},{"port":"5000/evil"}),
               ({"symbols":["IBM"]},{"tls_certificate_sha256":"0"*63})]
        with patch.object(ibkr,"_request_json") as request:
            for params,credentials in cases:
                with self.subTest(params=params,credentials=credentials),self.assertRaises(ConnectorError):ibkr.fetch(params,credentials)
        request.assert_not_called()

    def test_history_single_concurrency_and_exception_release(self):
        ibkr._history_lock.acquire()
        try:
            with self.assertRaisesRegex(ConnectorError,"one IBKR history"):
                ibkr.fetch({"mode":"history","conid":8314})
        finally:ibkr._history_lock.release()
        with patch.object(ibkr,"_request_json",side_effect=ConnectorError("fixture")),self.assertRaises(ConnectorError):
            ibkr.fetch({"mode":"history","conid":8314})
        self.assertTrue(ibkr._history_lock.acquire(blocking=False))
        ibkr._history_lock.release()

    def test_numeric_loopback_tls_identity_and_explicit_pin(self):
        certificate=b"test DER certificate"
        pin=hashlib.sha256(certificate).hexdigest()
        connection=ibkr._LoopbackConnection(5000,pin)
        plain,tls=MagicMock(),MagicMock()
        tls.getpeercert.return_value=certificate
        connection._context=MagicMock()
        connection._context.wrap_socket.return_value=tls
        with patch.object(ibkr.socket,"create_connection",return_value=plain) as connect:
            connection.connect()
        connect.assert_called_once_with(("127.0.0.1",5000),timeout=15)
        connection._context.wrap_socket.assert_called_once_with(plain,server_hostname="localhost")
        self.assertEqual(connection.certificate_sha256,pin)
        connection.close()
        mismatch=ibkr._LoopbackConnection(5000,"0"*64)
        mismatch._context=MagicMock();mismatch._context.wrap_socket.return_value=tls
        with patch.object(ibkr.socket,"create_connection",return_value=plain),self.assertRaisesRegex(ConnectorError,"pin changed"):
            mismatch.connect()
        tls.close.assert_called()

    def test_default_tls_verification_and_observation_cannot_send_http(self):
        strict=ibkr._LoopbackConnection(5000)
        self.assertEqual(strict._context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(strict._context.check_hostname)
        observed=ibkr._LoopbackConnection(5000,observe_only=True)
        with self.assertRaisesRegex(ConnectorError,"cannot send HTTP"):
            observed.request("GET","/")

    def test_redirect_response_cap_and_nonfinite_json_rejected(self):
        for status,content,length in [(302,b"{}",None),(200,b"{}",str(ibkr.MAX_BYTES+1)),
                                      (200,b'{"value":1e400}',None),(200,b'{"value":NaN}',None)]:
            connection=MagicMock();connection.getresponse.return_value.status=status
            connection.getresponse.return_value.getheader.return_value=length
            connection.getresponse.return_value.read.return_value=content
            with patch.object(ibkr,"_LoopbackConnection",return_value=connection),patch.object(ibkr,"_pace"),self.assertRaises(ConnectorError):
                ibkr._request_json(ibkr._PATHS["contracts"],{"symbols":"IBM"},5000,"")
            connection.close.assert_called_once()
        with self.assertRaises(ConnectorError):ibkr._request_json("/v1/api/portfolio/accounts",{},5000,"")

    def test_transport_sends_only_get_with_no_account_auth_headers(self):
        connection=MagicMock();connection.certificate_sha256="a"*64
        connection.getresponse.return_value.status=200
        connection.getresponse.return_value.getheader.return_value="2"
        connection.getresponse.return_value.read.return_value=b"{}"
        with patch.object(ibkr,"_LoopbackConnection",return_value=connection),patch.object(ibkr,"_pace"):
            raw,text,pin=ibkr._request_json(ibkr._PATHS["contracts"],{"symbols":"IBM"},5000,"")
        self.assertEqual(raw,{})
        self.assertEqual(connection.request.call_args.args,("GET","/v1/api/trsrv/stocks?symbols=IBM"))
        headers=connection.request.call_args.kwargs["headers"]
        self.assertFalse({"Cookie","Authorization"}&headers.keys())
        connection.connect.assert_called_once()


if __name__=="__main__":unittest.main()
