import contextlib
from copy import deepcopy
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error

from quantlab.cli import execute, parser
from quantlab.jobs import Jobs
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


class GraphBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name);self.service=Service(self.home)
        self.parent=self.service.import_research_file(b'x,y\n1,2\n2,4\n','fixture.csv',column_types={'x':'number','y':'number'},simulated=True)
        self.graph={'schema':'quantlab2.research-graph.v1','name':'SIMULATED chart recipe','hypothesis':'A deterministic API fixture',
            'project_id':None,'nodes':[{'id':'saved','operation':'dataset','request':{'dataset_id':self.parent['id']}},
            {'id':'chart','operation':'plot','request':{'spec':{'schema':'quantlab2.plot.v1','dataset_id':None,'records_hash':None,
            'collection':'records','collection_path':[],'type':'scatter','mappings':{'x':['x'],'y':['y']},'options':{'limit':100}}}}],
            'edges':[{'from':{'node':'saved','port':'dataset'},'to':{'node':'chart','port':'plot_data'}}],
            'layout':{'nodes':{'saved':{'x':0,'y':0},'chart':{'x':360,'y':0}},'viewport':{'x':0,'y':0,'zoom':1}}}

    def test_http_and_local_sdk_create_revise_execute_export_import_reopen(self):
        server,_=make_server(0,self.home);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            remote=APIClient('http://127.0.0.1:'+str(server.server_port),api_token(self.service.store))
            local=LocalClient(self.home)
            saved=remote.create_graph(self.graph);receipt=saved['receipt'];identifier=receipt['graph_id']
            self.assertEqual(remote.graph(identifier),local.graph(identifier))
            compiled=remote.compile_graph(self.graph)
            self.assertEqual(compiled['node_order'],['saved','chart'])
            self.assertTrue(remote.validate_graph(self.graph)['ready'])
            self.assertIn('plot',remote.graph_capabilities()['operations'])
            updated=deepcopy(self.graph);updated['name']='Revised fixture'
            second=remote.save_graph(identifier,updated,expected_revision=1,expected_receipt_hash=receipt['receipt_hash'])
            self.assertEqual(second['receipt']['revision'],2)
            self.assertEqual(remote.graph(identifier,1)['graph']['name'],self.graph['name'])
            with self.assertRaises(error.HTTPError) as stale:
                remote.save_graph(identifier,updated,expected_revision=1,expected_receipt_hash=receipt['receipt_hash'])
            self.assertIn(stale.exception.code,(400,422));stale.exception.close()
            run=remote.run_graph(identifier,revision=1,expected_receipt_hash=receipt['receipt_hash'])
            self.assertEqual(run['status'],'completed')
            self.assertEqual(remote.graph_run_receipt(run['id']),local.graph_run_receipt(run['id']))
            self.assertEqual([row['id'] for row in remote.graph_runs(identifier)],[run['id']])
            self.assertEqual(remote.graph_runs(identifier),local.graph_runs(identifier))
            self.assertTrue(local.reproduce_pipeline(run['workflow_id'])['matches'])
            exported=remote.export_graph(identifier,1);imported=remote.import_graph(exported)
            self.assertNotEqual(imported['receipt']['graph_id'],identifier)
            self.assertEqual(imported['graph'],saved['graph'])
            self.assertEqual(len(remote.graphs()),2)
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_queued_graph_execution_uses_the_revision_at_enqueue(self):
        saved=self.service.research_graphs(self.graph);receipt=saved['receipt'];identifier=receipt['graph_id']
        jobs=Jobs(self.service.store)
        with self.assertRaisesRegex(ValueError,'exact saved revision'):
            jobs.enqueue({'action':'graph_run','payload':{'graph_id':identifier}})
        job=jobs.enqueue({'action':'graph_run','payload':{'graph_id':identifier,'revision':1,'expected_receipt_hash':receipt['receipt_hash']}})
        changed=deepcopy(self.graph);changed['nodes'][1]['request']['spec']['type']='line'
        self.service.revise_research_graph(identifier,{'graph':changed,'expected_revision':1,'expected_receipt_hash':receipt['receipt_hash']})
        completed=jobs.run_next(self.service)
        self.assertEqual(completed['id'],job['id'])
        self.assertEqual(completed['state'],'succeeded',completed)
        run=completed['result'];self.assertEqual(run['graph_revision'],1)
        workflow=self.service.workflow(run['workflow_id'])
        plot=self.service.plot(workflow['steps'][1]['output']['plot_id'])
        self.assertEqual(plot['spec']['type'],'scatter')

    def test_cli_parity_and_export_preserves_existing_file(self):
        graphfile=self.home/'recipe.json';graphfile.write_text(json.dumps(self.graph))
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            execute(parser().parse_args(['--home',str(self.home),'graph-create','--file',str(graphfile)]))
        saved=json.loads(out.getvalue());identifier=saved['receipt']['graph_id']
        target=self.home/'export.json'
        with contextlib.redirect_stdout(io.StringIO()):
            execute(parser().parse_args(['--home',str(self.home),'graph-export',identifier,'--output',str(target)]))
        exported=target.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(FileExistsError):
            execute(parser().parse_args(['--home',str(self.home),'graph-export',identifier,'--output',str(target)]))
        self.assertEqual(target.read_bytes(),exported)
        with contextlib.redirect_stdout(io.StringIO()):
            execute(parser().parse_args(['--home',str(self.home),'graph-run',identifier,'--queue']))
        jobs=Jobs(self.service.store);job=jobs.get(jobs.list()[0]['id'])
        self.assertEqual(job['payload']['revision'],1)
        self.assertEqual(job['payload']['expected_receipt_hash'],saved['receipt']['receipt_hash'])

    def test_graph_posts_require_auth_same_origin_and_clean_query(self):
        server,_=make_server(0,self.home);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            payload=json.dumps({'graph':self.graph}).encode()
            token=api_token(self.service.store)
            cases=[('/api/research/graphs',{},403,False),
                   ('/api/research/graphs',{'Authorization':'Bearer '+token,'Origin':'https://evil.test'},403,False),
                   ('/api/research/graphs?ignored=1',{'Authorization':'Bearer '+token},400,True)]
            for path,headers,status,send_body in cases:
                with self.subTest(path=path,headers=bool(headers)):
                    with contextlib.closing(HTTPConnection('127.0.0.1',server.server_port,timeout=10)) as connection:
                        connection.putrequest('POST',path)
                        for name,value in {'Content-Type':'application/json','Content-Length':str(len(payload)),
                                           'Connection':'close',**headers}.items():
                            connection.putheader(name,value)
                        # Auth/origin rejection must arrive before body intake.
                        # Sending an unread body during that early close can
                        # reset a Windows socket before urllib sees the status.
                        connection.endheaders(payload if send_body else None)
                        with connection.getresponse() as response:
                            self.assertEqual(response.status,status)
                            self.assertIn('error',json.loads(response.read()))
            self.assertEqual(self.service.research_graphs(),[])
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
