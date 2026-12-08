"""Listing response contracts and historical-knowledge boundaries; no live calls."""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import unittest
from unittest.mock import MagicMock,patch
from urllib import error

from quantlab import listings
from quantlab import connectors
from quantlab.connectors import ConnectorError

KEY="UNIT_TEST_API_KEY"
RECEIPT="2026-12-05T20:00:00+00:00"


def csv_text(rows,header=listings.HEADERS):
    buffer=io.StringIO(newline="")
    writer=csv.writer(buffer);writer.writerow(header);writer.writerows(rows)
    return buffer.getvalue()


def row(symbol="ABC",ipo="2000-01-02",delisting="null",status="Active",name="Example Inc",exchange="NYSE",asset="Stock"):
    return [symbol,name,exchange,asset,ipo,delisting,status]


def fetched(rows,params=None,receipt=RECEIPT,header=listings.HEADERS):
    with patch.object(listings,"_request",return_value=csv_text(rows,header)) as request,patch.object(listings,"utcnow",return_value=receipt):
        result=listings.fetch("alpha_listings",params,{"api_key":KEY})
    return result,request


class ListingTests(unittest.TestCase):
    def test_fixed_request_and_complete_credential_free_raw_snapshot(self):
        result,request=fetched([row()],{"state":"active","date":"2019-01-02"})
        self.assertEqual(request.call_args.args[0],"https://www.alphavantage.co/query")
        self.assertEqual(request.call_args.args[1],{"function":"LISTING_STATUS","state":"active","date":"2019-01-02","apikey":KEY})
        self.assertEqual(request.call_args.kwargs,{"headers":{"Accept":"*/*"},"text":True,"retry_429":False})
        self.assertEqual(result["raw"],csv_text([row()]))
        self.assertNotIn(KEY,json.dumps(result))
        self.assertNotIn("apikey",result["request"]["params"])
        self.assertTrue(result["provenance"]["schema_validated"])
        self.assertFalse(result["provenance"]["coverage_certified"])

    def test_historical_date_is_not_historical_knowledge(self):
        result,_=fetched([row()],{"date":"2019-01-02"})
        record=result["records"][0]
        self.assertEqual(record["event_time"],"2019-01-02")
        self.assertEqual(record["requested_date"],"2019-01-02")
        for field in ("known_from","available_at","retrieved_at"):self.assertEqual(record[field],RECEIPT)
        self.assertEqual(record["available_at_basis"],"snapshot_first_observed")
        self.assertEqual(record["asof_basis"],"provider_retrospective_not_original_vintage")
        self.assertIsNone(record["security_id"])
        self.assertIsNone(record["issuer_id"])
        latest,_=fetched([row()])
        self.assertIsNone(latest["records"][0]["requested_date"])
        self.assertEqual(latest["records"][0]["event_time"],RECEIPT)

    def test_episode_and_fact_ids_are_independent_of_receipt(self):
        first,_=fetched([row()],{"date":"2019-01-02"})
        second,_=fetched([row()],{"date":"2022-01-03"},receipt="2026-12-05T21:00:00+00:00")
        a,b=first["records"][0],second["records"][0]
        self.assertEqual(a["listing_id"],b["listing_id"])
        self.assertEqual(a["fact_id"],b["fact_id"])
        self.assertEqual(len(a["listing_id"]),64)
        changed,_=fetched([row(delisting="2023-01-03",status="Delisted",name="Renamed Inc")],{"state":"delisted","date":"2024-01-02"})
        self.assertEqual(a["listing_id"],changed["records"][0]["listing_id"])
        self.assertNotEqual(a["fact_id"],changed["records"][0]["fact_id"])
        relisted,_=fetched([row(ipo="2010-11-18")])
        self.assertNotEqual(a["listing_id"],relisted["records"][0]["listing_id"])

    def test_future_delisting_fact_is_retained_and_warned(self):
        result,_=fetched([row(delisting="2022-01-03")],{"date":"2019-01-02"})
        self.assertEqual(result["records"][0]["delisting_date"],"2022-01-03")
        self.assertEqual(result["records"][0]["status"],"active")
        self.assertEqual(result["records"][0]["provider_status"],"Active")
        self.assertEqual(result["provenance"]["retrospective_future_delisting_rows"],1)
        self.assertTrue(any("future information" in warning for warning in result["warnings"]))

    def test_symbol_punctuation_and_provider_fields_are_preserved(self):
        values=[row("BRK.B"),row("BRK-B"),row("ABCpA")]
        result,_=fetched(values)
        self.assertEqual([r["symbol"] for r in result["records"]],["BRK.B","BRK-B","ABCpA"])
        self.assertEqual(result["records"][2]["original_fields"],dict(zip(listings.HEADERS,values[2])))
        self.assertEqual(len({r["listing_id"] for r in result["records"]}),3)

    def test_missing_dates_and_unknown_economic_fields_are_explicit_quarantine(self):
        values=[row(),row("MISSING",ipo="null"),row("ODD",asset="Unit"),row("BADDATE",ipo="2020-99-01")]
        result,_=fetched(values)
        self.assertEqual(len(result["records"]),1)
        self.assertEqual(len(result["quarantined_records"]),3)
        self.assertEqual(result["provenance"]["raw_row_count"],4)
        self.assertEqual(result["provenance"]["quarantine_count"],3)
        self.assertFalse(result["provenance"]["snapshot_complete"])
        self.assertFalse(result["validated_empty_response"])
        self.assertEqual(result["quarantined_records"][0]["original_fields"]["ipoDate"],"null")
        all_unknown,_=fetched([row(ipo="null")])
        self.assertEqual(all_unknown["records"],[])
        self.assertFalse(all_unknown["validated_empty_response"])

    def test_header_only_is_validated_empty_but_zero_header_is_not(self):
        result,_=fetched([],{"state":"delisted","date":"2019-01-02"})
        self.assertEqual(result["records"],[])
        self.assertTrue(result["validated_empty_response"])
        self.assertEqual(result["provenance"]["raw_row_count"],0)
        self.assertEqual(result["request"]["params"]["date"],"2019-01-02")
        for raw in ("","\ufeff","\n"):
            with patch.object(listings,"_request",return_value=raw),self.assertRaises(ConnectorError):
                listings.fetch("alpha_listings",{}, {"api_key":KEY})

    def test_malformed_or_changed_schema_is_not_silently_accepted(self):
        cases=[csv_text([row()],listings.HEADERS[:-1]),csv_text([row()],listings.HEADERS+("extra",)),
               csv_text([row()],listings.HEADERS[:-1]+("symbol",)),csv_text([row()[:-1]]),
               csv_text([row()])+ '"unterminated']
        for raw in cases:
            with patch.object(listings,"_request",return_value=raw),self.assertRaises(ConnectorError):
                listings.fetch("alpha_listings",{}, {"api_key":KEY})

    def test_http_200_error_json_is_not_an_empty_universe(self):
        for field in ("Error Message","Note","Information"):
            raw=json.dumps({field:"echo secret "+KEY})
            with patch.object(listings,"_request",return_value=raw):
                with self.assertRaises(ConnectorError) as error:listings.fetch("alpha_listings",{}, {"api_key":KEY})
            self.assertIn(field,str(error.exception));self.assertNotIn(KEY,str(error.exception))

    def test_contradictory_lifetimes_and_statuses_reject_snapshot(self):
        cases=[([row(ipo="2020-01-02")],{"date":"2019-01-02"}),
               ([row(delisting="2018-01-02")],{"date":"2019-01-02"}),
               ([row(ipo="2001-01-02",delisting="2000-01-02",status="Delisted")],{"state":"delisted"}),
               ([row(delisting="2022-01-03",status="Delisted")],{"state":"delisted","date":"2019-01-02"}),
               ([row(status="Delisted",delisting="2018-01-02")],{"state":"active"})]
        for values,params in cases:
            with self.subTest(values=values,params=params),self.assertRaises(ConnectorError):fetched(values,params)

    def test_overlapping_episodes_are_quarantined_and_disjoint_episodes_survive(self):
        values=[row(ipo="2000-01-01",delisting="2015-01-01",status="Delisted"),
                row(ipo="2010-01-01",delisting="2019-01-01",status="Delisted")]
        result,_=fetched(values,{"state":"delisted"})
        self.assertEqual(result["records"],[])
        self.assertEqual(len(result["quarantined_records"]),2)
        self.assertEqual(result["provenance"]["overlapping_episode_count"],2)
        self.assertFalse(result["validated_empty_response"])
        values=[row(ipo="1990-01-01",delisting="2008-01-01",status="Delisted"),
                row(ipo="2012-01-01",delisting="2018-01-01",status="Delisted")]
        result,_=fetched(values,{"state":"delisted","date":"2019-01-02"})
        self.assertEqual(len(result["records"]),2)
        self.assertNotEqual(result["records"][0]["listing_id"],result["records"][1]["listing_id"])
        self.assertEqual(result["provenance"]["overlapping_episode_count"],0)

    def test_nested_lifetime_overlap_quarantines_nonadjacent_intervals_only(self):
        values=[row(ipo="1990-01-01",delisting="2020-01-01",status="Delisted"),
                row(ipo="2000-01-01",delisting="2001-01-01",status="Delisted"),
                row(ipo="2005-01-01",delisting="2006-01-01",status="Delisted"),
                row(ipo="2022-01-01",delisting="2023-01-01",status="Delisted")]
        result,_=fetched(values,{"state":"delisted","date":"2025-01-02"})
        self.assertEqual([record["ipo_date"] for record in result["records"]],["2022-01-01"])
        self.assertEqual([record["row_number"] for record in result["quarantined_records"]],[1,2,3])
        self.assertEqual(result["provenance"]["lifetime_conflict_group_count"],1)
        self.assertEqual(result["provenance"]["raw_row_count"],result["provenance"]["record_count"]+result["provenance"]["quarantine_count"]+result["provenance"]["duplicate_rows_removed"])

    def test_overlapping_episode_duplicate_copies_are_all_quarantined(self):
        values=[row(ipo="2000-01-01"),row(ipo="2000-01-01"),row(ipo="2010-01-01"),row("UNRELATED")]
        result,_=fetched(values,{"date":"2019-01-02"})
        self.assertEqual([record["symbol"] for record in result["records"]],["UNRELATED"])
        self.assertEqual(result["provenance"]["quarantine_count"],3)
        self.assertEqual(result["provenance"]["duplicate_rows_removed"],0)
        self.assertEqual(result["provenance"]["duplicate_episodes"],[])
        self.assertEqual(result["provenance"]["overlapping_episode_count"],2)
        self.assertEqual(result["provenance"]["raw_row_count"],4)

    def test_already_conflicting_episode_still_quarantines_its_overlapping_neighbor(self):
        values=[row(ipo="2000-01-01",name="Issuer A"),row(ipo="2000-01-01",name="Issuer B"),
                row(ipo="2010-01-01",name="Issuer C"),row("UNRELATED")]
        result,_=fetched(values,{"date":"2019-01-02"})
        self.assertEqual([record["symbol"] for record in result["records"]],["UNRELATED"])
        self.assertEqual(result["provenance"]["conflicting_episode_count"],1)
        self.assertEqual(result["provenance"]["overlapping_episode_count"],2)
        self.assertEqual(result["provenance"]["quarantine_count"],3)

    def test_exact_economic_duplicates_are_counted_and_raw_rows_retained(self):
        result,_=fetched([row(),row()])
        provenance=result["provenance"]
        self.assertEqual(len(result["records"]),1)
        self.assertEqual(result["quarantined_records"],[])
        self.assertEqual(provenance["raw_row_count"],2)
        self.assertEqual(provenance["duplicate_rows_removed"],1)
        self.assertEqual(provenance["duplicate_episodes"][0]["removed_row_numbers"],[2])
        self.assertTrue(provenance["snapshot_complete"])
        self.assertEqual(result["raw"],csv_text([row(),row()]))

    def test_conflicting_episode_quarantines_every_row_including_repeated_fact(self):
        result,_=fetched([row(),row(),row(name="Conflicting issuer"),row("UNRELATED")])
        self.assertEqual([record["symbol"] for record in result["records"]],["UNRELATED"])
        self.assertEqual([record["row_number"] for record in result["quarantined_records"]],[1,2,3])
        self.assertEqual(result["provenance"]["duplicate_rows_removed"],0)
        self.assertEqual(result["provenance"]["conflicting_episode_count"],1)
        self.assertFalse(result["provenance"]["snapshot_complete"])
        self.assertFalse(result["validated_empty_response"])
        self.assertTrue(all("listing_id" in record and "fact_id" in record for record in result["quarantined_records"]))

    def test_observed_provider_duplicate_patterns_keep_unrelated_rows(self):
        values=[row("FUN",ipo="1987-01-01",name="Six Flags"),row("FUN",ipo="1987-01-01",name="Cedar Fair"),
                row("HUT",ipo="2018-01-01",name="Hut 8 Corp"),row("HUT",ipo="2018-01-01",name="Hut 8 Mining"),
                row("TEL",name="TE Connectivity plc"),row("TEL",name="TE Connectivity Ltd"),
                row("OKE"),row("OKE"),row("VIA"),row("VIA"),row("UNRELATED")]
        result,_=fetched(values,{"date":"2019-01-02"})
        provenance=result["provenance"]
        self.assertEqual([record["symbol"] for record in result["records"]],["OKE","VIA","UNRELATED"])
        self.assertEqual(provenance["quarantine_count"],6)
        self.assertEqual(provenance["duplicate_rows_removed"],2)
        self.assertEqual(provenance["conflicting_episode_count"],3)
        self.assertEqual(provenance["raw_row_count"],provenance["record_count"]+provenance["quarantine_count"]+provenance["duplicate_rows_removed"])
        self.assertTrue(any("back-project" in warning for warning in result["warnings"]))

    def test_limits_fail_without_partial_rows(self):
        with patch.object(listings,"MAX_RECORDS",1),self.assertRaisesRegex(ConnectorError,"no partial"):
            fetched([row(),row("DEF")])
        with patch.object(listings,"MAX_BYTES",10),self.assertRaisesRegex(ConnectorError,"8 MiB"):
            fetched([row()])

    def test_parameter_and_key_validation_happens_before_network(self):
        future=(datetime.now(timezone.utc)+timedelta(days=3)).date().isoformat()
        for params in ({"state":"ALL"},{"date":"2010-01-01"},{"date":future},{"date":"2019-02-30"},
                       {"date":None},{"limit":10},{"function":"OTHER"},{"state":[]}):
            with patch.object(listings,"_request") as request,self.assertRaises(ConnectorError):
                listings.fetch("alpha_listings",params,{"api_key":KEY})
            request.assert_not_called()
        for credentials in ({},{"api_key":"demo"},{"api_key":"YOUR_API_KEY"},{"api_key":KEY,"url":"https://example.com"}):
            with patch.object(listings,"_request") as request,self.assertRaises(ConnectorError):
                listings.fetch("alpha_listings",{},credentials)
            request.assert_not_called()

    def test_credential_echo_is_redacted_from_every_persisted_field(self):
        result,_=fetched([row(name="Echo "+KEY)])
        self.assertNotIn(KEY,json.dumps(result))
        self.assertIn("[REDACTED]",result["raw"])

    def test_failed_normalization_keeps_redacted_raw_and_key_free_request(self):
        raw=json.dumps({"Information":"secret echo "+KEY})
        with patch.object(listings,"_request",return_value=raw),patch.object(listings,"utcnow",return_value=RECEIPT):
            with self.assertRaises(listings.ListingValidationError) as captured:
                listings.fetch("alpha_listings",{"date":"2019-01-02"},{"api_key":KEY})
        failure=captured.exception
        self.assertNotIn(KEY,failure.raw_response)
        self.assertIn("[REDACTED]",failure.raw_response)
        self.assertEqual(failure.request["params"],{"function":"LISTING_STATUS","state":"active","date":"2019-01-02"})
        self.assertEqual(failure.fetched_at,RECEIPT)

    def test_archived_csv_replays_without_network_and_preserves_receipt(self):
        original,_=fetched([row()],{"date":"2019-01-02"})
        with patch.object(listings,"_request",side_effect=AssertionError("Replay attempted network")):
            replay=listings.normalize_listing_csv(original["raw"],{"date":"2019-01-02"},fetched_at=RECEIPT)
        self.assertEqual(original,replay)
        with self.assertRaises(ConnectorError):
            listings.normalize_listing_csv(original["raw"],{},fetched_at="2019-01-02T00:00:00")

    def test_historical_query_does_not_enter_an_earlier_information_cutoff(self):
        from quantlab.data_engineering import asof_records
        result,_=fetched([row()],{"date":"2019-01-02"})
        self.assertEqual(asof_records(result["records"],"2019-12-31T23:59:59+00:00"),[])
        self.assertEqual(len(asof_records(result["records"],"2026-12-05T20:00:01+00:00")),1)

    def test_json_unicode_escaped_credential_echo_is_redacted(self):
        encoded_key="\\u0055"+KEY[1:]
        raw='{"Information":"echo '+encoded_key+'","'+encoded_key+'":"field"}'
        with patch.object(listings,"_request",return_value=raw),patch.object(listings,"utcnow",return_value=RECEIPT):
            with self.assertRaises(listings.ListingValidationError) as captured:
                listings.fetch("alpha_listings",{},{"api_key":KEY})
        restored=json.loads(captured.exception.raw_response)
        self.assertNotIn(KEY,json.dumps(restored))
        self.assertIn("[REDACTED]",restored["Information"])

    def test_public_replay_does_not_attach_oversized_failure_body(self):
        with patch.object(listings,"MAX_BYTES",10):
            with self.assertRaises(listings.ListingValidationError) as captured:
                listings.normalize_listing_csv("x"*20,{},fetched_at=RECEIPT)
        self.assertIsNone(captured.exception.raw_response)
        self.assertEqual(captured.exception.raw_omitted_reason,"response_size_cap")

    def test_same_day_reuse_is_ambiguous_at_daily_precision(self):
        values=[row(ipo="2000-01-01",delisting="2020-01-02",status="Delisted"),
                row(ipo="2020-01-02",delisting="2022-01-03",status="Delisted")]
        result,_=fetched(values,{"state":"delisted","date":"2023-01-03"})
        self.assertEqual(result["records"],[])
        self.assertEqual(len(result["quarantined_records"]),2)
        self.assertTrue(all("same-day touching" in record["reason"] for record in result["quarantined_records"]))

    def test_provenance_uses_loaded_source_when_disk_changes(self):
        expected=hashlib.sha256(listings._SOURCE_BYTES).hexdigest()
        replacement=b"different on-disk adapter revision"
        with patch.object(listings.Path,"read_bytes",return_value=replacement) as disk:
            result=listings.normalize_listing_csv(csv_text([row()]),{},fetched_at=RECEIPT)
            with self.assertRaises(listings.ListingValidationError) as captured:
                listings.normalize_listing_csv("{}",{},fetched_at=RECEIPT)
        disk.assert_not_called()
        self.assertEqual(result["provenance"]["adapter_sha256"],expected)
        self.assertEqual(result["provenance"]["module_hashes"]["listings.py"],expected)
        self.assertEqual(captured.exception.adapter_sha256,expected)
        self.assertNotEqual(expected,hashlib.sha256(replacement).hexdigest())

    def test_listing_http429_issues_one_attempt_without_sleep(self):
        opener=MagicMock()
        opener.open.side_effect=error.HTTPError(listings.URL,429,"Rate limit",{"Retry-After":"0"},None)
        with patch.object(connectors.request,"build_opener",return_value=opener),patch.object(connectors.time,"sleep") as sleep:
            with self.assertRaisesRegex(ConnectorError,"HTTP 429"):
                listings.fetch("alpha_listings",{}, {"api_key":KEY})
        opener.open.assert_called_once()
        sleep.assert_not_called()

    def test_default_transport_retains_existing_bounded429_retry(self):
        response=MagicMock();response.headers={};response.read.return_value=b"fixture"
        context=MagicMock();context.__enter__.return_value=response
        opener=MagicMock()
        opener.open.side_effect=[error.HTTPError(listings.URL,429,"Rate limit",{"Retry-After":"0"},None),context]
        with patch.object(connectors.request,"build_opener",return_value=opener),patch.object(connectors.time,"sleep") as sleep:
            result=connectors._request(listings.URL,text=True)
        self.assertEqual(result,"fixture")
        self.assertEqual(opener.open.call_count,2)
        sleep.assert_called_once_with(.25)


if __name__=="__main__":unittest.main()
