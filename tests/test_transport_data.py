import base64
import copy
from datetime import datetime, timezone
import hashlib
import json
import unittest
from unittest.mock import patch

from quantlab import transport_data as cameras
from quantlab.connectors import ConnectorError

JPEG=b"\xff\xd8\xffpublic-roadway-test-image\xff\xd9"


def tfl():
    return [{"id":"JamCams_00002.00865","placeType":"JamCam","commonName":"Public roadway",
             "lat":51.6,"lon":-0.01,"additionalProperties":[{"key":"available","value":"true"},
              {"key":"imageUrl","value":"https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/00002.00865.jpg"},
              {"key":"view","value":"West","modified":"2026-12-02T14:35:21Z"}]}]


def ontario():
    return [{"Id":455,"Source":"COMPASS - Central","SourceId":"968-407 E/of Bethesda Rd","Roadway":"Highway407",
             "Direction":"Unknown","Latitude":43.992,"Longitude":-78.6864,"Location":"Public highway",
             "Views":[{"Id":815,"Url":"https://511on.ca/map/Cctv/815","Status":"Enabled","Description":"East"}]}]


class TransportCameraTests(unittest.TestCase):
    def test_keyless_tfl_catalog_is_bounded_and_does_not_claim_capture_time(self):
        with patch.object(cameras,"_request",return_value=tfl()) as api,patch.object(cameras,"_bytes_request") as image:
            result=cameras.fetch("tfl",{"mode":"cameras","limit":1,"bbox":[-1,51,1,52]})
        self.assertEqual(api.call_args.args[0],cameras.ENDPOINTS['tfl']);image.assert_not_called()
        record=result['records'][0]
        self.assertIsNone(record['event_time']);self.assertIsNone(record['capture_time']);self.assertIsNone(record['available_at'])
        self.assertEqual(record['latitude'],51.6);self.assertEqual(record['views'][0]['view_id'],record['camera_id'])

    def test_tfl_still_retains_exact_bytes_hash_provider_metadata_and_no_api_key(self):
        key="private-tfl-app-key"
        with patch.object(cameras,"_request",return_value=tfl()) as api,patch.object(cameras,"_bytes_request",return_value=JPEG) as image:
            result=cameras.fetch("tfl",{"mode":"camera_image","camera_id":"JamCams_00002.00865"},{"api_key":key})
        self.assertEqual(api.call_args.args[1],{"app_key":key})
        self.assertNotIn(key,str(image.call_args));self.assertNotIn(key,json.dumps(result))
        self.assertEqual(result['records'][0]['image_sha256'],hashlib.sha256(JPEG).hexdigest())
        raw=json.loads(result['raw']);self.assertEqual(base64.b64decode(raw['image_base64']),JPEG)
        self.assertEqual(raw['camera_metadata']['id'],'JamCams_00002.00865')
        self.assertIsNone(result['records'][0]['capture_time'])
        self.assertNotIn('image_redirects',image.call_args.kwargs)

    def test_ontario_uses_existing_free_key_for_api_only_and_exact_view_id(self):
        key='private-ontario-key'
        with patch.object(cameras,"_request",return_value=ontario()) as api,patch.object(cameras,"_bytes_request",return_value=JPEG) as image:
            result=cameras.fetch("ontario_511",{"mode":"camera_image","camera_id":455,"view_id":815},{"api_key":key})
        self.assertEqual(api.call_args.args[1],{"key":key,"format":"json"})
        self.assertEqual(image.call_args.args[0],'https://511on.ca/map/Cctv/815')
        self.assertNotIn(key,str(image.call_args));self.assertNotIn(key,json.dumps(result))
        self.assertEqual(result['records'][0]['selected_view_id'],'815')

    def test_image_retrieval_clock_is_recorded_after_the_bytes_arrive(self):
        completed=[]
        def download(*args, **kwargs):
            completed.append(datetime.now(timezone.utc))
            return JPEG
        with patch.object(cameras,'_request',return_value=tfl()),patch.object(cameras,'_bytes_request',side_effect=download):
            result=cameras.fetch('tfl',{'mode':'camera_image','camera_id':'JamCams_00002.00865'})
        self.assertEqual(len(completed),1)
        self.assertGreaterEqual(datetime.fromisoformat(result['fetched_at']),completed[0])
        self.assertEqual(result['records'][0]['known_from'],result['fetched_at'])

    def test_camera_url_cannot_redirect_key_or_select_arbitrary_hosts_paths(self):
        for url in ('http://511on.ca/map/Cctv/815','https://127.0.0.1/map/Cctv/815','https://511on.ca/map/Cctv/815?key=secret',
                    'https://on.stage.traveliq.co/map/Cctv/815','https://s3-eu-west-1.amazonaws.com/other-bucket/a.jpg'):
            raw=ontario();raw[0]['Views'][0]['Url']=url
            with self.subTest(url=url),patch.object(cameras,'_request',return_value=raw),patch.object(cameras,'_bytes_request') as image,self.assertRaises(ConnectorError):
                cameras.fetch('ontario_511',{'mode':'camera_image','camera_id':455},{'api_key':'test-key'})
            image.assert_not_called()

    def test_identity_disagreement_disabled_views_and_html_body_refused(self):
        for modify in ('wrong-view','disabled','duplicate'):
            raw=ontario()
            if modify=='wrong-view':raw[0]['Views'][0]['Url']='https://511on.ca/map/Cctv/999'
            elif modify=='disabled':raw[0]['Views'][0]['Status']='Disabled'
            else:raw.append(copy.deepcopy(raw[0]))
            with self.subTest(modify=modify),patch.object(cameras,'_request',return_value=raw),patch.object(cameras,'_bytes_request') as image,self.assertRaises(ConnectorError):
                cameras.fetch('ontario_511',{'mode':'camera_image','camera_id':455},{'api_key':'test-key'})
            image.assert_not_called()
        with patch.object(cameras,'_request',return_value=tfl()),patch.object(cameras,'_bytes_request',return_value=b'<html>Verification required</html>'),self.assertRaises(ConnectorError):
            cameras.fetch('tfl',{'mode':'camera_image','camera_id':'JamCams_00002.00865'})

    def test_missing_key_unknown_modes_and_invalid_limits_make_no_request(self):
        with patch.object(cameras,'_request') as api:
            for source,params,credentials in [('ontario_511',{'mode':'cameras'},{}),('tfl',{'mode':'events'},{}),
                ('tfl',{'mode':'cameras','limit':True},{}),('tfl',{'mode':'camera_image','camera_id':'../secret'},{}),
                ('tfl',{'mode':'camera_image','camera_id':'JamCams_00002.00865','endpoint':'https://evil.example'}, {})]:
                with self.subTest(source=source,params=params),self.assertRaises(ConnectorError):cameras.fetch(source,params,credentials)
        api.assert_not_called()


if __name__=='__main__':unittest.main()
