"""Versioned guided help, public feature registries and local tour progress."""
from __future__ import annotations
import argparse,json,math,re
from .store import ROOT,utcnow
from . import native

SETTING='learning_progress'
IDENTIFIER=re.compile(r'[a-z][a-z0-9_-]{0,99}\Z')
ROUTES={'workflow','overview','research','explorer','listeners','catalog','security','models','surface','rates','pricing','risk','backtest','paper','planning','fx','monitoring','experiments','operations','settings'}
REFERENCE_MARKER='<!-- GENERATED_REGISTRY_APPENDICES -->'
REFERENCE_START='<!-- BEGIN_GENERATED_REGISTRY -->'
REFERENCE_END='<!-- END_GENERATED_REGISTRY -->'

def _steps(content):
    return [step for chapter in content['chapters'] for step in chapter['steps']]

def content(service):
    path=ROOT/'data/learning.json'
    if not path.is_file():raise RuntimeError('Learning content is missing; repair this installation')
    result=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(result,dict) or not isinstance(result.get('chapters'),list):raise RuntimeError('Learning content has an invalid format')
    sources=service.catalog();methods=native.definitions()
    method_ids={row['id'] for row in methods};source_ids={row.get('id',row.get('source_id')) for row in sources}
    known={step.get('method_id') for chapter in result['chapters'] for step in chapter['steps']}
    missing=[row for row in methods if row['id'] not in known]
    if missing:
        result['chapters'].append({'id':'model-reference','title':'All model contracts','steps':[
            {'id':'model-'+row['id'],'title':row['name'],'route':'models','method_id':row['id'],'target':'#model-select',
             'minutes':.5,'body':row.get('description','')+' Select this model, inspect its hypothetical sample parameters and assumptions, and review the units in the model reference. Run explicitly to save a receipt; inspect convergence/acceptance and verify replay.'} for row in missing]})
    source_steps=[]
    for source in sources:
        identifier=source.get('id',source.get('source_id'));fields=source.get('credential_fields',[])
        setup=', '.join(field.get('label',field['name'])+(' (required)' if field.get('required') else ' (optional)') for field in fields)
        state=source.get('status','candidate')
        body=f"Source ID: {identifier}. Integration state: {state}. "
        if state in {'implemented','configurable'}:
            body+='Open the source card, read its parameters and permitted use, and configure it through the masked setup wizard. '
            body+=('Setup fields: '+setup+'. ') if setup else 'No credential fields are required for this source. '
            body+='Fetching is an explicit action; saved connection fields do not establish current connectivity. '
        else:
            body+='This catalog entry is not a working automatic feed. Review its documentation and supported manual import paths; no download is claimed. '
        if source.get('limitations'):body+=str(source['limitations'])
        source_steps.append({'id':'source-'+identifier,'title':source.get('name',identifier),'route':'catalog',
            'target':'#source-search','source_id':identifier,'minutes':.25,'body':body})
    if source_steps:result['chapters'].append({'id':'all-sources','title':'Every source and setup field','steps':source_steps})
    from .cli import parser
    command_parser=parser();commands=next(action for action in command_parser._actions if isinstance(action,argparse._SubParsersAction)).choices
    result['chapters'].append({'id':'all-commands','title':'Every terminal command','steps':[
        {'id':'command-'+name,'title':'Terminal: '+name,'route':'overview','target':'#workspace','minutes':.25,
         'body':'Use the installed Terminal shortcut or run from the application folder. This command is explained below; the tour does not execute it.\n\n'+command.format_help().rstrip()} for name,command in sorted(commands.items())]})
    ids=set()
    for chapter in result['chapters']:
        if not IDENTIFIER.fullmatch(str(chapter.get('id',''))) or not chapter.get('title') or not isinstance(chapter.get('steps'),list):raise RuntimeError('Invalid learning chapter')
        for step in chapter['steps']:
            identifier=step.get('id','')
            if not isinstance(identifier,str) or not IDENTIFIER.fullmatch(identifier) or identifier in ids:raise RuntimeError('Learning step IDs must be unique')
            if step.get('route','overview') not in ROUTES or not isinstance(step.get('body'),str) or not step.get('title'):raise RuntimeError('Invalid learning step')
            if step.get('method_id') is not None and step['method_id'] not in method_ids:raise RuntimeError('Unknown learning model')
            if step.get('source_id') is not None and step['source_id'] not in source_ids:raise RuntimeError('Unknown learning source')
            minutes=step.get('minutes',.5)
            if type(minutes) not in (int,float) or not math.isfinite(minutes) or not 0<minutes<=30:raise RuntimeError('Invalid learning duration')
            ids.add(identifier)
    if len(ids)>1000:raise RuntimeError('Learning manifest exceeds its supported step count')
    base=sum(float(step.get('minutes',.5)) for step in _steps(result))
    result['estimated_minutes']={'min':5*math.ceil(base/5),'max':5*math.ceil(base*1.35/5)}
    result['estimate_note']='Reading and navigation estimate. Model runs, data downloads and provider sign-ins can take longer. Pause and resume at any point.'
    result['coverage']={'methods':len(methods),'sources':len(sources),'commands':len(commands),'steps':len(ids),'chapters':len(result['chapters'])}
    result['progress']=progress(service,result)
    return result

def progress(service,manifest):
    raw=service.store.setting(SETTING,{})
    if not isinstance(raw,dict):raw={}
    ids={step['id'] for step in _steps(manifest)}
    visited=raw.get('visited_step_ids',[])
    if not isinstance(visited,list):visited=[]
    visited=list(dict.fromkeys(item for item in visited if isinstance(item,str) and item in ids))
    status=raw.get('status','new')
    if not isinstance(status,str) or status not in {'new','accepted','later','declined','complete'}:status='new'
    step_id=raw.get('step_id')
    if not isinstance(step_id,str) or step_id not in ids:step_id=next((step['id'] for step in _steps(manifest)),None)
    return {'version':str(manifest.get('version','1')),'status':status,'step_id':step_id,'visited_step_ids':visited,
            'updated_at':raw.get('updated_at')}

def update_progress(service,body):
    if not isinstance(body,dict) or set(body)-{'action','step_id'} or not isinstance(body.get('action'),str) or body['action'] not in {'accept','decline','later','visit','complete','reset'}:
        raise ValueError('Tour progress accepts action and optional step_id')
    manifest=content(service);ids={step['id'] for step in _steps(manifest)}
    step_id=body.get('step_id')
    if step_id is not None and (not isinstance(step_id,str) or step_id not in ids):raise ValueError('Choose an existing tour step')
    action=body['action']
    if action=='visit' and step_id is None:raise ValueError('Visiting a tour step requires step_id')
    # Read/merge/write inside one transaction so two desktop/browser sessions
    # cannot silently drop each other's visited steps.
    with service.store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        stored=db.execute('SELECT value FROM settings WHERE key=?',(SETTING,)).fetchone()
        raw=json.loads(stored[0]) if stored else {}
        if not isinstance(raw,dict):raw={}
        visited=raw.get('visited_step_ids',[])
        if not isinstance(visited,list):visited=[]
        visited=list(dict.fromkeys(item for item in visited if isinstance(item,str) and item in ids))
        saved_step=raw.get('step_id')
        if not isinstance(saved_step,str) or saved_step not in ids:saved_step=manifest['chapters'][0]['steps'][0]['id']
        state={'version':str(manifest.get('version','1')),'status':raw.get('status','new'),
            'step_id':step_id or saved_step,
            'visited_step_ids':visited,'updated_at':utcnow()}
        if action=='reset':state.update(status='new',step_id=manifest['chapters'][0]['steps'][0]['id'],visited_step_ids=[])
        elif action=='visit':
            if step_id not in visited:visited.append(step_id)
            state['status']='accepted'
        else:state['status']={'accept':'accepted','decline':'declined','later':'later','complete':'complete'}[action]
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(SETTING,json.dumps(state,allow_nan=False)))
    return state

def reference_appendix(service):
    lines=['## Complete method contracts','', 'These templates are hypothetical inputs, not market observations. Rate/volatility units, observation frequency, acceptance gates and source bindings must be checked before use.','']
    for method in native.definitions():
        lines.extend(['### '+method['id']+' — '+method['name'],'',method.get('description',''),'',
            'Parameters: '+', '.join('`'+str(item)+'`' for item in method.get('parameters',[]))+'.',''])
        lines.extend('- '+str(item) for item in method.get('assumptions',[]))
        lines.extend(['','Hypothetical complete sample:','','```json',json.dumps(method.get('sample_params',{}),indent=2,ensure_ascii=False,allow_nan=False),'```',''])
    lines.extend(['## Complete source catalog and setup fields','','An entry marked manual/candidate is not a working automated integration. Provider credentials and saved user values are never included here.',''])
    for source in service.catalog():
        identifier=source.get('id',source.get('source_id'))
        lines.extend(['### '+identifier+' — '+source.get('name',identifier),'',
            'State: `'+str(source.get('status','candidate'))+'`. Free tier: '+str(source.get('free_tier','unspecified'))+'.',''])
        for field in source.get('credential_fields',[]):
            lines.append('- `'+field['name']+'`: '+field.get('label',field['name'])+'; '+('required' if field.get('required') else 'optional')+'; '+('masked' if field.get('secret',True) else 'nonsecret setup field')+'.')
        if not source.get('credential_fields'):lines.append('No credential fields declared.')
        for key in ('limitations','docs_url','terms_url'):
            if source.get(key):lines.extend(['',key.replace('_',' ').capitalize()+': '+str(source[key])])
        lines.extend(['','Provider parameter template:','','```json',json.dumps(source.get('sample_params',{}),indent=2,ensure_ascii=False,allow_nan=False),'```',''])
    from .cli import parser
    command_parser=parser();subs=next(action for action in command_parser._actions if isinstance(action,argparse._SubParsersAction))
    lines.extend(['## Complete terminal command reference','','Run commands from the app folder or use the installed Terminal shortcut. `--home` selects a workspace.',''])
    for name,command in sorted(subs.choices.items()):lines.extend(['### '+name,'','```text',command.format_help().rstrip(),'```',''])
    return '\n'.join(lines)

def manual(service,identifier):
    manifest=content(service)
    entries=[row for row in manifest.get('manuals',[]) if row.get('id')==identifier]
    if len(entries)!=1:raise KeyError('Manual not found')
    entry=entries[0];filename=entry.get('filename','')
    if not isinstance(filename,str) or not re.fullmatch(r'[A-Z][A-Z0-9_]*\.md',filename):raise RuntimeError('Invalid bundled manual filename')
    folder=(ROOT/'docs/manuals').resolve();path=(folder/filename).resolve()
    if not path.is_relative_to(folder) or not path.is_file():raise RuntimeError('Bundled manual is unavailable')
    if path.stat().st_size>4*1024*1024:raise RuntimeError('Bundled manual exceeds its display size')
    markdown=path.read_text(encoding='utf-8')
    if REFERENCE_MARKER in markdown:markdown=markdown.replace(REFERENCE_MARKER,reference_appendix(service))
    elif REFERENCE_START in markdown:
        markdown=re.sub(re.escape(REFERENCE_START)+r'.*?'+re.escape(REFERENCE_END),lambda _:reference_appendix(service),markdown,flags=re.S)
    return {'id':identifier,'title':entry['title'],'filename':filename,'markdown':markdown}

_IMAGE_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
_IMAGE_MIME={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif'}

def manual_image(name):
    if not isinstance(name,str) or not _IMAGE_NAME.fullmatch(name) or name.startswith('.'):
        raise KeyError('Manual image not found')
    folder=(ROOT/'docs/manuals/images').resolve()
    path=(folder/name).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise KeyError('Manual image not found')
    mime=_IMAGE_MIME.get(path.suffix.lower())
    if mime is None:
        raise KeyError('Manual image not found')
    if path.stat().st_size>12*1024*1024:
        raise RuntimeError('Manual image exceeds its display size')
    return name, path.read_bytes(), mime
