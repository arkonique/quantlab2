"""Regional AIS bounds, client-credential privacy and source-specific clocks."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib import error, parse

from quantlab import barentswatch_data as ais
from quantlab.connectors import ConnectorError


NOW=datetime(2026,12,8,16,tzinfo=timezone.utc)
PAIR={"client_id":"synthetic-user@example.invalid:QuantLab2","client_secret":"synthetic-private-ais-secret"}
TOKEN="synthetic-private-bearer-token"
BBOX=[5.2,60.3,5.4,60.5]
LATEST={"mode":"latest","bbox":BBOX}


def vessel(**extra):
    return {"mmsi":257111020,"msgtime":"2026-12-08T12:00:00Z","msgtimeStatic":"2026-12-06T16:00:00Z",
            "latitude":60.4,"longitude":5.3,"speedOverGround":5.5,"name":"Synthetic vessel",
            "imoNumber":9074729,"draught":14,**extra}


class BarentsWatchTests(unittest.TestCase):
    def fetch(self,params=LATEST,document=None):
        raw=json.dumps([vessel()] if document is None else document,indent=2)
        with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token",return_value=TOKEN) as token,patch.object(ais,"_request",return_value=raw) as request:
            result=ais.fetch("barentswatch_ais",params,PAIR)
        return result,request,token,raw

    def test_latest_uses_current_server_prefix_bounded_full_json_post_and_no_persisted_secrets(self):
        result,request,token,raw=self.fetch()
        self.assertEqual(request.call_args.args[0],"https://live.ais.barentswatch.no/live/v1/latest/combined")
        self.assertEqual(request.call_args.kwargs["headers"],{"Authorization":"Bearer "+TOKEN})
        body=request.call_args.kwargs["body"]
        self.assertEqual((body["modelType"],body["modelFormat"]),("Full","Json"))
        self.assertEqual(body["geometry"],{"type":"Polygon","coordinates":[[[5.2,60.3],[5.4,60.3],[5.4,60.5],[5.2,60.5],[5.2,60.3]]]})
        self.assertFalse(request.call_args.kwargs["retry_429"])
        token.assert_called_once_with(PAIR)
        self.assertEqual(result["raw"],raw)
        self.assertFalse(result["provenance"]["token_retained"])
        self.assertEqual(result["request"]["method"],"POST")
        for value in (*PAIR.values(),TOKEN):
            self.assertNotIn(value,json.dumps(result))

    def test_explicit_mmsis_limit_and_string_normalization(self):
        result,request,_,_=self.fetch({"mode":"latest","mmsis":["257111020"]})
        self.assertEqual(request.call_args.kwargs["body"]["mmsi"],[257111020])
        self.assertEqual(result["records"][0]["mmsi"],"257111020")
        self.assertNotIn("geometry",request.call_args.kwargs["body"])

    def test_position_static_and_publication_clocks_are_distinct(self):
        result,_,_,_=self.fetch()
        row,=result["records"]
        self.assertEqual(row["event_time"],"2026-12-08T12:00:00+00:00")
        self.assertEqual(row["static_message_time"],"2026-12-06T16:00:00+00:00")
        self.assertEqual(row["known_from"],NOW.isoformat())
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["imo_number"],"9074729")
        self.assertTrue(row["imo_checksum_valid"])
        self.assertEqual(row["speed_over_ground_reported"],5.5)
        self.assertNotIn("speed_over_ground_knots",row)

    def test_draught_scaling_censoring_and_missing_imo_or_coordinates(self):
        for draught,exact,lower,censored in ((14,1.4,None,False),(255,None,25.5,True),(0,None,None,False),(None,None,None,False)):
            with self.subTest(draught=draught):
                result,_,_,_=self.fetch(document=[vessel(draught=draught,imoNumber=0,latitude=91,longitude=181)])
                row,=result["records"]
                self.assertEqual((row["draught_m"],row["draught_lower_bound_m"],row["draught_censored_high"]),(exact,lower,censored))
                self.assertIsNone(row["imo_number"])
                self.assertIsNone(row["latitude"])
                self.assertIsNone(row["longitude"])
                self.assertFalse(row["position_available"])
        result,_,_,_=self.fetch(document=[vessel(imoNumber=9999999,msgtimeStatic="0001-01-01T00:00:00Z")])
        self.assertIsNone(result["records"][0]["imo_number"])
        self.assertFalse(result["records"][0]["imo_checksum_valid"])
        self.assertIsNone(result["records"][0]["static_message_time"])

    def test_search_uses_current_v2_historic_prefix_and_timeStamp(self):
        result,request,_,_=self.fetch({"mode":"search","query":"Synthetic"},[{"mmsi":257111020,"name":"Synthetic","timeStamp":"2026-12-08T12:00:00Z"}])
        self.assertEqual(request.call_args.args,("https://historic.ais.barentswatch.no/open/v2/historic/search",{"q":"Synthetic"}))
        self.assertEqual(result["records"][0]["record_type"],"ais_vessel_search")

    def test_track_routes_use_json_and_explicit_recent_range(self):
        result,request,_,_=self.fetch({"mode":"track_24h","mmsi":"257111020"})
        self.assertTrue(request.call_args.args[0].endswith("/open/v1/historic/trackslast24hours/257111020"))
        self.assertEqual(request.call_args.args[1],{"modelFormat":"Json"})
        params={"mode":"tracks","mmsi":257111020,"start":"2026-12-08T10:00:00Z","end":"2026-12-08T14:00:00Z","filter_satellite_positions":False}
        result,request,_,_=self.fetch(params)
        self.assertIn("/open/v1/historic/tracks/257111020/2026-12-08T10%3A00%3A00%2B00%3A00/",request.call_args.args[0])
        self.assertEqual(request.call_args.args[1]["filterSatellitePositions"],"false")
        self.assertIsNone(result["records"][0]["available_at"])

    def test_area_presence_has_interval_evidence_without_invented_observation_time(self):
        params={"mode":"area_mmsis","bbox":BBOX,"start":"2026-12-07T16:00:00Z","end":"2026-12-08T15:00:00Z"}
        result,request,_,raw=self.fetch(params,[257111020,257111021])
        self.assertTrue(request.call_args.args[0].endswith("/open/v1/historic/mmsiinarea"))
        body=request.call_args.kwargs["body"]
        self.assertEqual(set(body),{"polygon","msgTimeFrom","msgTimeTo"})
        self.assertLessEqual(result["provenance"]["scope"]["bbox_area_upper_bound_km2"],500)
        self.assertEqual(result["records"][0]["mmsi"],"257111020")
        self.assertIsNone(result["records"][0]["event_time"])
        self.assertEqual(result["raw"],raw)

    def test_open_area_retains_valid_multi_polygon_as_reference(self):
        geometry={"type":"MultiPolygon","coordinates":[[[[5,60],[6,60],[6,61],[5,60]]]]}
        result,request,_,_=self.fetch({"mode":"open_area"},geometry)
        self.assertEqual(request.call_args.args[0],ais.LIVE+"/v1/openaisarea")
        self.assertEqual(result["records"][0]["geometry"],geometry)
        bad={"type":"MultiPolygon","coordinates":[[[[5,60],[6,60],[6,61],[200,60]]]]}
        with self.assertRaises(ConnectorError):
            self.fetch({"mode":"open_area"},bad)

    def test_bad_pair_bounds_geometry_dates_hosts_and_modes_fail_before_authentication(self):
        invalid=[{"mode":"latest"},{**LATEST,"mmsis":[257111020]}, {"mode":"latest","mmsis":[True]},
                 {"mode":"latest","mmsis":[257111020,"257111020"]}, {"mode":"latest","mmsis":[257111020]*101},
                 {**LATEST,"bbox":[5,60,5,61]}, {**LATEST,"bbox":[-180,-90,180,90]}, {**LATEST,"url":"https://other.example"},
                 {**LATEST,"since":"2026-12-01T00:00:00Z"}, {**LATEST,"limit":True}, {**LATEST,"offset":-1},
                 {"mode":"search","query":""}, {"mode":"search","query":"x"*101}, {"mode":"stream"},
                 {"mode":"tracks","mmsi":257111020,"start":"2026-11-01T00:00:00Z","end":"2026-12-01T00:00:00Z"},
                 {"mode":"area_mmsis","bbox":BBOX,"start":"2026-11-30T00:00:00Z","end":"2026-12-08T00:00:00Z"},
                 {"mode":"tracks","mmsi":257111020,"start":"2026-12-07","end":"2026-12-08"}]
        with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token") as token,patch.object(ais,"_request") as request:
            for body in invalid:
                with self.subTest(body=body),self.assertRaises(ConnectorError):
                    ais.fetch("barentswatch_ais",body,PAIR)
            for pair in ({},{"client_id":"x"},{**PAIR,"other":"x"},{**PAIR,"client_secret":"bad\nsecret"}):
                with self.subTest(fields=list(pair)),self.assertRaises(ConnectorError):
                    ais.fetch("barentswatch_ais",LATEST,pair)
        token.assert_not_called()
        request.assert_not_called()

    def test_invalid_positions_identifiers_tracks_and_schema_do_not_become_observations(self):
        cases=[[vessel(mmsi=0)],[vessel(latitude=92)],[vessel(speedOverGround=-1)],[vessel(speedOverGround=float("inf"))],
               [vessel(draught=256)],[vessel(imoNumber=True)],[vessel(msgtime="2026-12-08T12:00:00")],
               [vessel(),vessel()],{"error":"failed"}]
        for document in cases:
            with self.subTest(kind=type(document).__name__),self.assertRaises(ConnectorError):
                self.fetch(document=document)
        with self.assertRaises(ConnectorError):
            self.fetch({"mode":"latest","mmsis":[257111021]})
        with self.assertRaises(ConnectorError):
            self.fetch({"mode":"tracks","mmsi":257111020,"start":"2026-12-08T13:00:00Z","end":"2026-12-08T14:00:00Z"})

    def test_local_paging_preserves_all_raw_and_valid_empty_is_distinct(self):
        raw=[vessel(mmsi=257111020+index) for index in range(4)]
        result,request,_,text=self.fetch({**LATEST,"offset":1,"limit":2},raw)
        self.assertEqual([row["provider_row_index"] for row in result["records"]],[1,2])
        self.assertEqual(result["provenance"]["selection"]["next_offset"],3)
        self.assertEqual(result["raw"],text)
        self.assertNotIn("limit",request.call_args.kwargs["body"])
        empty,_,_,_=self.fetch(document=[])
        self.assertTrue(empty["provenance"]["validated_empty_response"])
        outside,_,_,_=self.fetch({**LATEST,"offset":5},raw)
        self.assertFalse(outside["provenance"]["validated_empty_response"])

    def test_access_token_or_credential_echo_and_provider_errors_are_redacted(self):
        result,_,_,_=self.fetch(document=[vessel(echo=" ".join([*PAIR.values(),TOKEN]))])
        for value in (*PAIR.values(),TOKEN):
            self.assertNotIn(value,json.dumps(result))
        with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token",return_value=TOKEN),patch.object(ais,"_request",side_effect=ConnectorError("failed "+TOKEN+" "+PAIR['client_secret'])):
            with self.assertRaises(ConnectorError) as caught:
                ais.fetch("barentswatch_ais",LATEST,PAIR)
        self.assertNotIn(TOKEN,str(caught.exception))
        self.assertNotIn(PAIR["client_secret"],str(caught.exception))
        escaped=json.dumps([vessel(echo=TOKEN)]).replace('synthetic','\\u0073ynthetic')
        with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token",return_value=TOKEN),patch.object(ais,"_request",return_value=escaped):
            cleaned=ais.fetch("barentswatch_ais",LATEST,PAIR)
        self.assertNotIn(TOKEN,json.dumps(cleaned))
        self.assertNotIn(TOKEN,json.loads(cleaned["raw"])[0]["echo"])
        self.assertTrue(cleaned["provenance"]["credential_echo_redacted"])

    def test_token_form_uses_fixed_https_post_scope_ais_no_authorization_header(self):
        response=MagicMock()
        response.__enter__.return_value=response
        response.read.return_value=json.dumps({"access_token":TOKEN,"token_type":"Bearer","expires_in":3600}).encode()
        opener=MagicMock()
        opener.open.return_value=response
        with patch.object(ais.request,"build_opener",return_value=opener):
            self.assertEqual(ais._token(PAIR),TOKEN)
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,ais.TOKEN_URL)
        self.assertEqual(req.get_method(),"POST")
        self.assertEqual(parse.parse_qs(req.data.decode()),{key:[value] for key,value in {**PAIR,"scope":"ais","grant_type":"client_credentials"}.items()})
        self.assertEqual(req.get_header("Content-type"),"application/x-www-form-urlencoded")
        self.assertIsNone(req.get_header("Authorization"))

    def test_token_errors_bad_schema_and_oversize_never_echo_secret_response_bodies(self):
        cases=[{"error":PAIR["client_secret"]},{"access_token":TOKEN,"token_type":"other","expires_in":3600},
               {"access_token":TOKEN,"token_type":"Bearer","expires_in":True}]
        for document in cases:
            response=MagicMock()
            response.__enter__.return_value=response
            response.read.return_value=json.dumps(document).encode()
            opener=MagicMock()
            opener.open.return_value=response
            with patch.object(ais.request,"build_opener",return_value=opener),self.assertRaises(ConnectorError) as caught:
                ais._token(PAIR)
            self.assertNotIn(PAIR["client_secret"],str(caught.exception))
            self.assertNotIn(TOKEN,str(caught.exception))
        stream=io.BytesIO(PAIR["client_secret"].encode())
        failure=error.HTTPError(ais.TOKEN_URL,401,"Unauthorized",{},stream)
        opener.open.side_effect=failure
        with patch.object(ais.request,"build_opener",return_value=opener),self.assertRaisesRegex(ConnectorError,"HTTP 401"):
            ais._token(PAIR)
        self.assertTrue(stream.closed)
        response.read.return_value=b'x'*65537
        opener.open.side_effect=None
        opener.open.return_value=response
        with patch.object(ais.request,"build_opener",return_value=opener),self.assertRaises(ConnectorError):
            ais._token(PAIR)

    def test_catalog_requires_both_masked_fields_and_has_honest_regional_scope(self):
        path=Path(__file__).resolve().parents[1]/"data/barentswatch_sources.json"
        source,=json.loads(path.read_text())
        self.assertEqual(source["id"],"barentswatch_ais")
        self.assertTrue(source["key_required"])
        self.assertEqual({field["name"] for field in source["credential_fields"]},{"client_id","client_secret"})
        self.assertTrue(all(field["secret"] and field["required"] for field in source["credential_fields"]))
        self.assertIn("14",source["history"])
        ais._plan(source["sample_params"],NOW)

    def test_service_dispatch_preserves_raw_and_only_validated_provider_empty(self):
        from quantlab.service import Service
        with tempfile.TemporaryDirectory() as home:
            service=Service(home)
            service.save_connection({"source_id":"barentswatch_ais","credentials":PAIR,
                                     "entitlement":{"personal_use":True,"storage":True,"display":True}})
            raw=json.dumps([vessel(draught=255)],indent=2)
            with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token",return_value=TOKEN),patch.object(ais,"_request",return_value=raw):
                metadata=service.fetch({"source_id":"barentswatch_ais","params":LATEST})
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"],raw)
            row,=service.store.dataset(metadata["id"])["records"]
            self.assertIsNone(row["draught_m"])
            self.assertEqual(row["draught_lower_bound_m"],25.5)
            for value in (*PAIR.values(),TOKEN):
                self.assertNotIn(value,json.dumps(metadata))
            with patch.object(ais,"_now",return_value=NOW),patch.object(ais,"_token",return_value=TOKEN),patch.object(ais,"_request",return_value='[]'):
                empty=service.fetch({"source_id":"barentswatch_ais","params":LATEST})
            self.assertEqual(service.store.dataset(empty["id"])["records"],[])


if __name__=="__main__":
    unittest.main()
