"""GFW aggregates retain exact raw evidence and distinguish counts from tracks."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from quantlab import global_shipping_data as shipping
from quantlab.connectors import ConnectorError


TOKEN = "synthetic-private-gfw-token"
KEY = {"api_key":TOKEN}
BASE = {"start":"2026-11-01","end":"2026-11-02"}
BBOX = [103.7,1.1,104.0,1.4]
PRESENCE = shipping.ACTIVITY_DATASETS["presence"]
PORT_VISITS = shipping.EVENT_DATASETS["port_visit"]


def activity(rows=None):
    return {"total":1,"metadata":{},"entries":[{PRESENCE:[
        {"date":"2026-11-01","flag":"SGP","hours":3.5,"lat":1.2,"lon":103.8,"vesselIDs":2}
    ] if rows is None else rows}]}


def event(identifier="synthetic-event",**changes):
    return {"id":identifier,"type":"port_visit","start":"2012-01-01T00:00:00Z",
            "end":"2026-12-01T00:00:00Z","position":{"lat":1.2,"lon":103.8},
            "vessel":{"id":"synthetic-fused-id","ssvid":"123456789"},
            "port_visit":{"confidence":4},**changes}


def events(rows=None,**changes):
    return {"limit":2,"offset":0,"nextOffset":2,"total":10,
            "metadata":{"datasets":[PORT_VISITS],"dateRange":{"from":BASE["start"],"to":BASE["end"]}},
            "entries":[event(),event("synthetic-event-2")] if rows is None else rows,**changes}


def stats(**changes):
    return {"numEvents":10,"numFlags":2,"numVessels":4,"flags":["SGP", ""],
            "timeseries":[{"date":"2026-11-01T00:00:00.000Z","value":3}],**changes}


class GlobalShippingTests(unittest.TestCase):
    def fetch(self,params,document):
        raw=json.dumps(document,indent=2)
        with patch.object(shipping,"_request",return_value=raw) as request:
            result=shipping.fetch("global_fishing_watch",params,KEY)
        return result,request,raw

    def test_presence_uses_pinned_official_report_and_exact_raw_without_keys(self):
        params={"mode":"activity",**BASE,"bbox":BBOX}
        result,request,raw=self.fetch(params,activity())
        self.assertEqual(request.call_args.args[0],shipping.GFW_BASE+"/4wings/report")
        self.assertEqual(request.call_args.kwargs["headers"],{"Authorization":"Bearer "+TOKEN})
        self.assertEqual(request.call_args.args[1]["datasets[0]"],PRESENCE)
        self.assertEqual(request.call_args.kwargs["body"],{"geojson":{"type":"Polygon","coordinates":[[[103.7,1.1],[104.0,1.1],[104.0,1.4],[103.7,1.4],[103.7,1.1]]]}})
        self.assertFalse(request.call_args.kwargs["retry_429"])
        self.assertEqual(result["raw"],raw)
        self.assertNotIn(TOKEN,json.dumps(result))
        row=result["records"][0]
        self.assertEqual((row["hours"],row["vessel_count"],row["event_time"]),(3.5,2,"2026-11-01"))
        self.assertEqual(row["event_time_precision"],"date")
        self.assertEqual(row["location_role"],"0.1_degree_grid_cell_center")
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"],result["fetched_at"])
        self.assertFalse(result["provenance"]["complete_global_ais"])

    def test_activity_local_pages_keep_full_raw_and_do_not_sum_unique_vessels(self):
        rows=[{**activity()["entries"][0][PRESENCE][0],"flag":f} for f in ("SGP","PAN","LBR")]
        result,_,raw=self.fetch({"mode":"activity",**BASE,"bbox":BBOX,"offset":1,"limit":1},activity(rows))
        self.assertEqual([v["flag"] for v in result["records"]],["PAN"])
        self.assertEqual(result["provenance"]["selection"]["next_offset"],2)
        self.assertEqual(result["provenance"]["selection"]["provider_rows"],3)
        self.assertIn('"LBR"',raw)

    def test_flags_are_constructed_from_bounded_iso_values_not_arbitrary_sql(self):
        _,request,_=self.fetch({"mode":"activity",**BASE,"bbox":BBOX,"flags":["PAN","SGP"]},activity())
        self.assertEqual(request.call_args.args[1]["filters[0]"],"flag IN ('PAN','SGP')")

    def test_events_preserve_long_overlap_unknown_publication_and_provider_page(self):
        result,request,_=self.fetch({"mode":"events",**BASE,"bbox":BBOX,"limit":2,"vessel_types":["CARGO"]},events())
        self.assertEqual(request.call_args.args[0],shipping.GFW_BASE+"/events")
        self.assertEqual(request.call_args.kwargs["body"]["vesselTypes"],["CARGO"])
        row=result["records"][0]
        self.assertEqual(row["event_time"],"2012-01-01T00:00:00+00:00")
        self.assertEqual(row["provider_record"]["port_visit"]["confidence"],4)
        self.assertIsNone(row["available_at"])
        self.assertEqual(result["provenance"]["selection"]["provider_next_offset"],2)
        self.assertFalse(result["provenance"]["selection"]["complete_query"])

    def test_ongoing_events_and_unknown_positions_are_not_invented(self):
        result,_,_=self.fetch({"mode":"events",**BASE,"limit":2},events([event(end=None,position=None)]))
        self.assertIsNone(result["records"][0]["event_end"])
        self.assertIsNone(result["records"][0]["latitude"])

    def test_worldwide_statistics_separate_interval_summary_and_daily_count(self):
        result,request,_=self.fetch({"mode":"event_stats",**BASE},stats())
        self.assertNotIn("geometry",request.call_args.kwargs["body"])
        self.assertEqual(request.call_args.kwargs["body"]["timeseriesInterval"],"DAY")
        summary,day=result["records"]
        self.assertEqual((summary["num_events"],day["value"]),(10,3))
        self.assertEqual(summary["interval_end_exclusive"],"2026-11-02")
        self.assertIn("not_verified_arrivals",day["count_semantics"])

    def test_legitimate_empty_activity_and_event_pages_require_schema_validation(self):
        for params,document in [({"mode":"activity",**BASE,"bbox":BBOX},activity([])),
                                ({"mode":"events",**BASE,"limit":2},events([],total=0,nextOffset=None))]:
            result,_,_=self.fetch(params,document)
            self.assertEqual(result["records"],[])
            self.assertTrue(result["provenance"]["schema_validated"])
            self.assertTrue(result["provenance"]["validated_empty_response"])

    def test_all_parameter_and_credential_failures_precede_network(self):
        good={"mode":"activity",**BASE,"bbox":BBOX}
        invalid=[None,{}, {**good,"mode":[]},{**good,"url":"https://example.invalid"},
                 {**good,"limit":True},{**good,"offset":-1},{**good,"bbox":[-180,-90,180,90]},
                 {**good,"bbox":[170,-1,-170,1]},{**good,"bbox":[103,1,float('nan'),2]},
                 {**good,"end":BASE["start"]},{**good,"end":"2027-01-01"},
                 {**good,"dataset":"raw-ais"},{**good,"flags":["PAN');DROP TABLE"]},
                 {**good,"flags":["PAN","PAN"]},{"mode":"events",**BASE,"vessel_types":["WRONG"]},
                 {"mode":"events",**BASE,"event_type":"arbitrary"}]
        with patch.object(shipping,"_request") as request:
            for params in invalid:
                with self.subTest(params=params),self.assertRaises(ConnectorError):
                    shipping.fetch("global_fishing_watch",params,KEY)
            for key in (None,{}, {"api_key":"bad key"},{"api_key":TOKEN,"url":"x"}):
                with self.subTest(key_shape=type(key).__name__),self.assertRaises(ConnectorError):
                    shipping.fetch("global_fishing_watch",good,key)
            request.assert_not_called()

    def test_activity_rejects_alias_drift_duplicates_nonfinite_and_wrong_dates(self):
        duplicate=activity();duplicate["entries"][0][PRESENCE]*=2
        wrong=activity();wrong["entries"][0]["public-global-presence:latest"]=wrong["entries"][0].pop(PRESENCE)
        for document in [duplicate,wrong,activity([{**activity()["entries"][0][PRESENCE][0],"date":"2026-11-02"}]),
                         activity([{**activity()["entries"][0][PRESENCE][0],"hours":float('inf')}]),
                         activity([{**activity()["entries"][0][PRESENCE][0],"vesselIDs":1.5}])]:
            with self.subTest(document=document),self.assertRaises(ConnectorError):
                self.fetch({"mode":"activity",**BASE,"bbox":BBOX},document)

    def test_events_reject_mismatched_identity_page_and_time(self):
        cases=[events([event(),event()]),events([event(type="fishing")]),events(offset=1),events(limit=3),events(total=1),
               events(nextOffset=0),events([event(start="2027-01-01T00:00:00Z",end=None)]),
               events([event(position={"lat":125,"lon":103})]),events(metadata={"datasets":[]}),
               events([event(start="2026-11-01",end=None)])]
        for document in cases:
            with self.subTest(document=document),self.assertRaises(ConnectorError):
                self.fetch({"mode":"events",**BASE,"limit":2},document)

    def test_stats_reject_non_daily_utc_invalid_counts_and_duplicate_buckets(self):
        cases=[stats(numEvents=-1),stats(numVessels=True),stats(timeseries=[{"date":"2026-11-01T00:00:01Z","value":1}]),
               stats(timeseries=stats()["timeseries"]*2),stats(timeseries=[{"date":"2026-11-02T00:00:00Z","value":1}])]
        for document in cases:
            with self.subTest(document=document),self.assertRaises(ConnectorError):
                self.fetch({"mode":"event_stats",**BASE},document)

    def test_malformed_json_error_payload_and_echoed_keys_never_persist(self):
        for raw in ('{"entries":[],"entries":[]}', '{"error":"no access"}', '{"x":NaN}',json.dumps({"echo":TOKEN}),None):
            with self.subTest(raw_type=type(raw).__name__),patch.object(shipping,"_request",return_value=raw),self.assertRaises(ConnectorError):
                shipping.fetch("global_fishing_watch",{"mode":"activity",**BASE,"bbox":BBOX},KEY)

    def test_unicode_escaped_credentials_in_values_and_object_keys_never_persist(self):
        encoded="".join("\\u%04x"%ord(c) for c in TOKEN)
        for raw in ('{"echo":"'+encoded+'"}', '{"'+encoded+'":[]}'):
            self.assertNotIn(TOKEN,raw)
            with patch.object(shipping,"_request",return_value=raw),self.assertRaisesRegex(ConnectorError,"echoed a credential"):
                shipping.fetch("global_fishing_watch",{"mode":"activity",**BASE,"bbox":BBOX},KEY)


if __name__ == "__main__":
    unittest.main()
