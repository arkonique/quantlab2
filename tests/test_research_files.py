import base64
import contextlib
import hashlib
from http.client import HTTPConnection
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab import research_files as files
from quantlab.cli import execute, parser
from quantlab.sdk import LocalClient, APIClient
from quantlab.server import make_server, api_token
from quantlab.service import Service
from quantlab.store import digest


class FileIntakeTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='quantlab-file-intake-')
        self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name)
        self.service=Service(self.home)

    def ingest(self,data,filename='table.csv',**options):
        return self.service.import_research_file(data,filename,**options)

    def test_exact_csv_bytes_and_explicit_types_preserve_identifiers(self):
        data=b'postal,value,active,missing,date,release\r\n00102,2.5,true,,2025-01-01,2025-01-02T08:00:00Z\r\n'
        metadata=self.ingest(data,column_types={'value':'number','active':'boolean','missing':'integer'},clock_columns={'event_time':'date'})
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertEqual((row['postal'],row['value'],row['active'],row['missing']),('00102',2.5,True,None))
        self.assertEqual(row['event_time'],'2025-01-01')
        self.assertEqual(row['event_time_precision'],'date')
        self.assertIsNone(row['available_at'])
        self.assertEqual(row['retrieved_at'],row['known_from'])
        info,original=self.service.research_file(metadata['id'])
        self.assertEqual(original,data)
        self.assertEqual(info['sha256'],hashlib.sha256(data).hexdigest())
        self.assertEqual(info['parsed_rows'],1)

    def test_json_nested_values_and_explicit_author_publication(self):
        source=[{'site':{'id':'A','release':'2025-01-02T09:00:00-05:00'},'features':{'value':2},'date':'2025-01-01'}]
        data=json.dumps(source,indent=2).encode()
        metadata=self.ingest(data,'sites.json',clock_columns={'event_time':'date','available_at':['site','release']},availability_policy='user_asserted')
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertEqual(row['site'],source[0]['site'])
        self.assertEqual(row['features'],source[0]['features'])
        self.assertEqual(row['available_at'],'2025-01-02T14:00:00+00:00')
        self.assertEqual(self.service.research_file(metadata['id'])[1],data)
        self.assertEqual(self.service.store.dataset_raw(metadata['id'])['raw']['document'],source)

    def test_unknown_publication_remains_excluded_from_historical_selection(self):
        metadata=self.ingest(b'[ {"available_at":"2020-01-01T00:00:00Z","value":2} ]','values.json')
        self.assertIsNone(self.service.store.dataset(metadata['id'])['records'][0]['available_at'])
        self.assertEqual(self.service.store.dataset(metadata['id'],as_of='2026-01-01T00:00:00Z')['records'],[])

    def test_explicit_missing_publication_remains_unknown_and_duplicate_json_keys_reject(self):
        metadata=self.ingest(b'[{"release":null,"value":1}]','values.json',clock_columns={'available_at':'release'},availability_policy='user_asserted')
        self.assertIsNone(self.service.store.dataset(metadata['id'])['records'][0]['available_at'])
        with self.assertRaises(ValueError):self.ingest(b'[{"value":1,"value":2}]','duplicate.json')

    def test_filename_paths_controls_devices_and_bidi_rejected_before_writes(self):
        for name in ('../a.csv','C:\\a.csv','/a.csv','a/b.csv','CON.txt','a\n.csv','x\u202etxt.csv','a.csv ','a.csv.'):
            with self.subTest(name=name),self.assertRaises(ValueError):self.ingest(b'x\n1\n',name)
        self.assertEqual(self.service.store.datasets(),[])

    def test_supported_opaque_files_have_metadata_not_invented_table_rows(self):
        for name,data in [('data.parquet',b'PAR1opaquePAR1'),('document.pdf',b'%PDF-1.7\nopaque document'),('notes café.txt','π\r\nU0001f6a6'.encode())]:
            with self.subTest(name=name):
                metadata=self.ingest(data,name)
                info,original=self.service.research_file(metadata['id'])
                self.assertEqual(original,data)
                self.assertEqual(info['kind'],'opaque')
                self.assertEqual(info['parsed_rows'],0)
                self.assertEqual(metadata['count'],1)

    def test_image_envelope_is_explorer_compatible_and_exact(self):
        image=b'II*\0retained TIFF bytes'
        metadata=self.ingest(image,'scene.tif',simulated=True)
        snapshot=self.service.store.dataset_raw(metadata['id'])
        raw=snapshot['raw']
        self.assertEqual(base64.b64decode(raw['image_base64']),image)
        self.assertEqual(raw['image_base64'],raw['asset_base64'])
        self.assertTrue(metadata['simulated'])
        self.assertEqual(self.service.store.dataset(metadata['id'])['records'][0]['image_sha256'],hashlib.sha256(image).hexdigest())

    def test_invalid_types_clocks_media_and_json_do_not_save(self):
        cases=[(b'x\nNaN\n','x.csv',{'column_types':{'x':'number'}}),
               (b'x\n2.5\n','x.csv',{'column_types':{'x':'integer'}}),
               (b'x\ntrue\n','x.csv',{'column_types':{'missing':'boolean'}}),
               (b'x\n1\n','x.csv',{'clock_columns':{'known_from':'x'}}),
               (b'x\n2025-01-01\n','x.csv',{'clock_columns':{'available_at':'x'},'availability_policy':'user_asserted'}),
               (b'{"x":NaN}','x.json',{}),(b'not TIFF','x.tif',{}),(b'bad\xff','notes.txt',{}),
               (b'x\n1\n','x.csv',{'media_type':'text/html'})]
        for data,name,options in cases:
            with self.subTest(name=name,options=options),self.assertRaises(ValueError):self.ingest(data,name,**options)
        self.assertEqual(self.service.store.datasets(),[])

    def test_size_and_row_caps_checked_before_blobs_are_published(self):
        with patch.object(files,'MAX_BYTES',4),self.assertRaises(ValueError):self.ingest(b'12345','x.txt')
        with patch.object(files,'MAX_ROWS',1),self.assertRaises(ValueError):self.ingest(b'x\n1\n2\n')
        self.assertEqual(self.service.store.datasets(),[])
        self.assertEqual(list((self.home/'blobs').iterdir()),[])

    def test_resealed_file_payload_cannot_contradict_exact_byte_hash(self):
        metadata=self.ingest(b'hello\n','x.txt')
        snapshot=self.service.store.dataset_raw(metadata['id'])
        raw=snapshot['raw'];raw['asset_base64']=base64.b64encode(b'changed').decode()
        metadata['raw_hash']=self.service.store.blob(raw)
        with self.service.store.connect() as db:db.execute('UPDATE datasets SET metadata=?,raw_hash=? WHERE id=?',(json.dumps(metadata),metadata['raw_hash'],metadata['id']))
        with self.assertRaisesRegex(RuntimeError,'content integrity'):self.service.research_file(metadata['id'])

    def test_local_sdk_cli_roundtrip_and_no_clobber(self):
        source=self.home/'own notes.txt';data='original\r\nπ'.encode();source.write_bytes(data)
        output=io.StringIO()
        with contextlib.redirect_stdout(output):execute(parser().parse_args(['--home',str(self.home),'import-file',str(source)]))
        metadata=json.loads(output.getvalue())
        self.assertEqual(LocalClient(self.home).research_file(metadata['id']),data)
        target=self.home/'download.txt'
        with contextlib.redirect_stdout(io.StringIO()):execute(parser().parse_args(['--home',str(self.home),'research-file',metadata['id'],'--output',str(target)]))
        self.assertEqual(target.read_bytes(),data)
        with self.assertRaises(FileExistsError):execute(parser().parse_args(['--home',str(self.home),'research-file',metadata['id'],'--output',str(target)]))
        self.assertEqual(target.read_bytes(),data)


class FileIntakeAPITests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-file-api-');self.addCleanup(folder.cleanup)
        self.service=Service(folder.name)
        self.server,_=make_server(0,folder.name)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.base='http://127.0.0.1:'+str(self.server.server_port)
        self.token=api_token(self.service.store)
        self.client=APIClient(self.base,self.token)

    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join()

    def post(self,data=b'hello',**headers):
        defaults={'Content-Type':'application/octet-stream','X-QuantLab-Filename':'notes.txt','X-QuantLab-Client':'dashboard'}
        defaults.update(headers)
        return request.urlopen(request.Request(self.base+'/api/research/files',data=data,headers=defaults),timeout=10)

    def test_auth_origin_and_csrf_rejected_before_import(self):
        cases = [({},401), ({'Cookie':'quantlab_session='+self.token,'Origin':'https://evil.example'},403),
                 ({'Authorization':'Bearer '+self.token,'Sec-Fetch-Site':'cross-site'},403),
                 ({'Cookie':'quantlab_session='+self.token,'X-QuantLab-Client':None},403)]
        with patch('quantlab.service.Service.import_research_file') as imported:
            for headers,status in cases:
                with self.subTest(headers=list(headers)):
                    connection=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
                    try:
                        connection.putrequest('POST','/api/research/files')
                        defaults={'Content-Type':'application/octet-stream','Content-Length':'5',
                                  'X-QuantLab-Filename':'notes.txt','X-QuantLab-Client':'dashboard','Connection':'close'}
                        for name,value in (defaults|headers).items():
                            if value is not None:connection.putheader(name,value)
                        # Rejection must arrive before an unauthorized body is
                        # sent; unread payload bytes can reset Windows sockets.
                        connection.endheaders()
                        with connection.getresponse() as response:
                            self.assertEqual(response.status,status)
                            self.assertIn('error',json.loads(response.read()))
                    finally:connection.close()
            imported.assert_not_called()
        self.assertEqual(self.service.store.datasets(),[])

    def test_sdk_binary_upload_download_json_is_exact_not_reserialized(self):
        data=b' [ {"id":"001","value":2} ]\r\n'
        metadata=self.client.import_research_file(data,'données.json')
        self.assertEqual(self.client.research_file(metadata['id']),data)
        with request.urlopen(request.Request(self.base+'/api/research/files/'+metadata['id'],headers={'Authorization':'Bearer '+self.token}),timeout=10) as response:
            self.assertEqual(response.read(),data)
            self.assertIn('donn%C3%A9es.json',response.headers['Content-Disposition'])
        with self.assertRaises(error.HTTPError) as caught:request.urlopen(self.base+'/api/research/files/'+metadata['id'],timeout=10)
        self.assertEqual(caught.exception.code,401);caught.exception.close()

    def test_headers_paths_options_and_size_reject_without_writes(self):
        with patch.object(Service,'import_research_file',side_effect=AssertionError('Invalid headers must reject before import')) as imported:
            for headers in ({'X-QuantLab-Filename':'..%2Fsecret.txt'}, {'X-QuantLab-File-Options':'%%%bad'},
                            {'Content-Type':'application/json'},{'Content-Length':str(files.MAX_BYTES+1)},
                            {'Transfer-Encoding':'chunked'}):
                with self.subTest(headers=headers):
                    with contextlib.closing(http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)) as connection:
                        connection.putrequest('POST','/api/research/files')
                        defaults={'Authorization':'Bearer '+self.token,'Content-Type':'application/octet-stream',
                                  'Content-Length':'5','X-QuantLab-Filename':'notes.txt',
                                  'X-QuantLab-Client':'dashboard','Connection':'close'}
                        for name,value in (defaults|headers).items():connection.putheader(name,value)
                        # Header errors must respond before reading a declared
                        # body. Sending unread bytes during the early close can
                        # reset Windows sockets before the client sees the 400.
                        connection.endheaders()
                        with connection.getresponse() as response:
                            self.assertEqual(response.status,400)
                            self.assertIn('error',json.loads(response.read()))
            imported.assert_not_called()
        self.assertEqual(self.service.store.datasets(),[])

    def test_binary_route_exceeds_normal_json_limit_and_download_hash_verifies(self):
        data=b'a'*(8*1024*1024+1)
        metadata=self.client.import_research_file(data,'large.txt')
        self.assertEqual(self.client.research_file(metadata['id']),data)
        self.assertEqual(metadata['provenance']['file_import']['parsed_rows'],0)


@unittest.skipUnless(os.environ.get('QUANTLAB_RESEARCH_LIVE_HOME'),'explicitly built Docker runtime required')
class RealFileResearchTests(unittest.TestCase):
    def test_original_parquet_stays_opaque_until_selected_code_decodes_it(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-parquet-files-') as folder:
            home=Path(folder);service=Service(home)
            receipt=home/'research-runtime/image-receipt.json';receipt.parent.mkdir()
            shutil.copyfile(Path(os.environ['QUANTLAB_RESEARCH_LIVE_HOME'])/'research-runtime/image-receipt.json',receipt)
            producer=service.run_research_script({'code':"import pandas as pd\npd.DataFrame({'x':[1,2,3],'y':[3,5,7]}).to_parquet('/outputs/original.parquet',index=False)"})
            self.assertEqual(producer['status'],'succeeded',producer)
            original=service.research_artifact(producer['id'],producer['artifacts'][0]['id'])[1]
            metadata=service.import_research_file(original,'own table.parquet',simulated=True)
            self.assertEqual(metadata['provenance']['file_import']['kind'],'opaque')
            code="""import json
from pathlib import Path
import pyarrow.parquet as pq
m=json.loads(Path('/data/manifest.json').read_text())
table=pq.read_table(m['assets'][0]['path'])
Path('/outputs/rows.json').write_text(json.dumps(table.to_pylist()))
"""
            run=service.run_research_script({'code':code,'dataset_ids':[metadata['id']],'asset_selections':[{'dataset_id':metadata['id']}]})
            self.assertEqual(run['status'],'succeeded',run)
            rows=json.loads(service.research_artifact(run['id'],run['artifacts'][0]['id'])[1])
            self.assertEqual(rows,[{'x':1,'y':3},{'x':2,'y':5},{'x':3,'y':7}])
            self.assertTrue(service.reproduce_research_script(run['id'])['matches'])
            self.assertEqual(service.research_file(metadata['id'])[1],original)

    def test_actual_user_tiff_and_utf8_files_stage_readonly_and_reproduce(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-real-files-') as folder:
            home=Path(folder);service=Service(home)
            receipt=home/'research-runtime/image-receipt.json';receipt.parent.mkdir()
            shutil.copyfile(Path(os.environ['QUANTLAB_RESEARCH_LIVE_HOME'])/'research-runtime/image-receipt.json',receipt)
            source=json.loads((Path(__file__).resolve().parents[1]/'build/free-geospatial-live/sentinel_public_cog.json').read_text())
            raw=json.loads(source['raw']) if isinstance(source['raw'],str) else source['raw']
            image=base64.b64decode(raw['image_base64'],validate=True)
            text='exact original\r\nπ U0001f6a6'.encode()
            pdf=(Path(__file__).resolve().parents[1]/'docs/manuals/pdf/LIMITATIONS.pdf').read_bytes()
            first=service.import_research_file(image,'my scene.tif',simulated=True)
            second=service.import_research_file(text,'my notes.txt')
            third=service.import_research_file(pdf,'my document.pdf')
            code="""import json,hashlib
from pathlib import Path
import rasterio
m=json.loads(Path('/data/manifest.json').read_text());assets=m['assets']
pixels=next(a for a in assets if a['media_type']=='image/tiff');notes=next(a for a in assets if a['media_type']=='text/plain')
document=next(a for a in assets if a['media_type']=='application/pdf');pdf=Path(document['path']).read_bytes();assert pdf.startswith(b'%PDF-')
data=Path(notes['path']).read_bytes();assert data.decode('utf-8').endswith('π U0001f6a6')
with rasterio.open(pixels['path']) as raster:width=raster.width
try:Path(notes['path']).write_bytes(b'changed');raise AssertionError('input writable')
except OSError:pass
Path('/outputs/features.json').write_text(json.dumps([{'image_width':width,'text_sha256':hashlib.sha256(data).hexdigest(),'pdf_sha256':hashlib.sha256(pdf).hexdigest()}]))
"""
            run=service.run_research_script({'code':code,'dataset_ids':[first['id'],second['id'],third['id']],
                'asset_selections':[{'dataset_id':first['id']},{'dataset_id':second['id']},{'dataset_id':third['id']}]})
            self.assertEqual(run['status'],'succeeded',run)
            self.assertTrue(run['cleanup_complete'])
            values=json.loads(service.research_artifact(run['id'],run['artifacts'][0]['id'])[1])[0]
            self.assertEqual(values,{'image_width':1830,'text_sha256':hashlib.sha256(text).hexdigest(),'pdf_sha256':hashlib.sha256(pdf).hexdigest()})
            published=service.publish_research_artifact({'script_id':run['id'],'artifact_id':run['artifacts'][0]['id']})
            self.assertTrue(published['simulated'])
            self.assertEqual({p['id'] for p in published['provenance']['parents']},{first['id'],second['id'],third['id']})
            self.assertTrue(service.reproduce_research_script(run['id'])['matches'])
            self.assertEqual(service.research_file(first['id'])[1],image)
            self.assertEqual(service.research_file(second['id'])[1],text)
            self.assertEqual(service.research_file(third['id'])[1],pdf)


if __name__=='__main__':unittest.main()
