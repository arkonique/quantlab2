"""Seed explicitly simulated, clocked research data under build/ for UI QA."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab.service import Service


def seed(home):
    home = home.resolve()
    if not home.is_relative_to(ROOT / 'build'):
        raise ValueError('Research QA fixtures must stay under the project build directory')
    service = Service(home)
    beginning = datetime(2026, 1, 1, 16, tzinfo=timezone.utc)
    iso = lambda value: value.isoformat().replace('+00:00', 'Z')
    rows, execution = [], []
    for i in range(48):
        decision = beginning + timedelta(days=i)
        feature, second = math.sin(i/5)+i*.1, math.cos(i/4)
        rows.append({'event_time':iso(decision), 'available_at':iso(decision-timedelta(hours=1)),
            'symbol':'QA', 'entity_id':'site:qa', 'feature':feature, 'feature2':second,
            'feature_available_at':iso(decision-timedelta(hours=1)),
            'feature2_available_at':iso(decision-timedelta(hours=1)),
            'future_return':feature*.001+second*.0005+math.sin(i)*.0001,
            'future_return_label_end':iso(decision+timedelta(days=1)),
            'future_return_available_at':iso(decision+timedelta(days=1,hours=1)),
            'close':100+i*.3, 'volume':10000, 'unit':'synthetic research units'})
        if i < 24:
            for j,symbol in enumerate(('AAA','BBB')):
                execution.append({'event_time':iso(decision),'available_at':iso(decision-timedelta(hours=1)),
                    'signal_available_at':iso(decision-timedelta(hours=1)),'symbol':symbol,
                    'close':100+i*(.2 if j==0 else -.1),'volume':10000,
                    'target_weight':.5 if i%7==0 else None})
    def save(name,records):
        return service.store.save_dataset({'source_id':'synthetic_research_qa','simulated':True,
            'fetched_at':'2026-03-01T00:00:00Z','records':records,'raw':{'synthetic':True,'records':records},
            'warnings':['SIMULATED fixture. All publication clocks are authored QA assumptions, not market history.'],
            'provenance':{'synthetic':True}},name)
    features=save('SIMULATED · clocked features and future labels',rows)
    bars=save('SIMULATED · two-symbol execution bars',execution)
    selection={'dataset_id':features['id'],'feature_fields':[['feature']],
        'target_field':['future_return'],'decision_time_field':['event_time'],
        'feature_available_field':['available_at'],'target_available_field':['future_return_available_at'],
        'label_end_field':['future_return_label_end'],'as_of':'2026-03-01T00:00:00Z'}
    variants=[]
    for field in ('feature','feature2'):
        variants.append(service.run({'method':'factor','params':{},
            'hypothesis':'SIMULATED comparison: '+field+' against an authored future label.',
            'research_selection':{**selection,'feature_fields':[[field]]}}))
    chart=service.plots({'name':'SIMULATED · research feature','spec':{'schema':'quantlab2.plot.v1',
        'dataset_id':features['id'],'records_hash':features['records_hash'],'raw_hash':features['raw_hash'],
        'collection':'records','collection_path':[],'type':'line',
        'mappings':{'x':['event_time'],'y':['feature']},'options':{'limit':5000,'title':'SIMULATED feature'}}})
    code="""import json
from pathlib import Path
manifest = json.loads(Path('/data/manifest.json').read_text())
rows = json.loads(Path(manifest['datasets'][0]['records_path']).read_text())
Path('/outputs/features.json').write_text(json.dumps(rows, allow_nan=False))
print('Copied', len(rows), 'simulated rows; source publication clocks are authored test assumptions.')
"""
    script=service.save_research_script({'name':'SIMULATED · retained feature-table draft','language':'python',
        'code':code,'inputs':{'purpose':'UI QA only'},'dataset_ids':[features['id']],
        'asset_selections':[],'timeout_seconds':30})
    project=service.projects({'name':'SIMULATED Research workflow',
        'hypothesis':'Does one authored feature explain more of an authored future label than a second feature?',
        'notes':'Synthetic UI/native integration fixture. It provides no evidence of market predictability. Use a factor cutoff of 2026-03-01T00:00:00Z.',
        'artifacts':[{'kind':'dataset','id':features['id'],'label':'Clocked synthetic features'},
                     {'kind':'dataset','id':bars['id'],'label':'Complete synthetic execution panel'},
                     *[{'kind':'experiment','id':v['id'],'label':'Synthetic factor variant '+str(i+1)} for i,v in enumerate(variants)],
                     {'kind':'plot','id':chart['id']},{'kind':'script','id':script['id']}],
        'entity_mappings':[{'entity_type':'site','entity_id':'site:qa','entity_name':'Simulated site',
            'issuer_id':'research:qa','issuer_name':'Simulated issuer','effective_from':'2026-01-01',
            'effective_to':None,'available_at':'2026-01-02T00:00:00Z',
            'evidence':[{'kind':'dataset','id':features['id']}],'notes':'Authored fixture, not an issuer-reference claim.'}]})
    manifest={'synthetic':True,'state_directory':str(home),'project_id':project['project_id'],
        'feature_dataset_id':features['id'],'execution_dataset_id':bars['id'],
        'experiment_ids':[v['id'] for v in variants],'plot_id':chart['id'],'script_id':script['id'],
        'factor_cutoff':'2026-03-01T00:00:00Z','default_fields':selection}
    (home/'research-qa.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(manifest))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home',type=Path,default=ROOT/'build/explorer-qa-state')
    seed(parser.parse_args().home)
