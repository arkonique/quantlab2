import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error, request

from quantlab import native
from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


class ResearchWorkflowAPITests(unittest.TestCase):
    def test_native_mixed_workflow_reopens_and_reproduces_through_both_clients(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder)
            server, _ = make_server(0, folder)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = 'http://127.0.0.1:' + str(server.server_port)
                client = APIClient(base, api_token(service.store))
                params = next(item['sample_params'] for item in native.definitions() if item['id']=='pricing')
                spec = {'name':'Native workflow API fixture', 'steps':[{'id':'option', 'operation':'model', 'method':'pricing', 'params':params}]}
                saved = client.pipeline(spec)
                self.assertEqual(saved['status'], 'completed', saved.get('failure'))
                identifier = saved['id']
                self.assertEqual(client.workflow(identifier)['receipt_hash'], saved['receipt_hash'])
                local = LocalClient(Path(folder))
                self.assertTrue(local.reproduce_pipeline(identifier)['matches'])
                replay = client.reproduce_pipeline(identifier)
                self.assertTrue(replay['matches'])
                self.assertEqual(replay['provider_requests'], 0)
                capture = io.StringIO()
                with contextlib.redirect_stdout(capture):
                    execute(parser().parse_args(['--home',folder,'reproduce-workflow',identifier]))
                self.assertTrue(json.loads(capture.getvalue())['matches'])
                with self.assertRaises(error.HTTPError) as rejected:
                    request.urlopen(base + '/api/workflows/' + identifier)
                self.assertEqual(rejected.exception.code,401)
                rejected.exception.close()
            finally:
                server.shutdown();server.server_close();thread.join()


if __name__ == '__main__':
    unittest.main()
