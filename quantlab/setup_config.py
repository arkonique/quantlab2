"""Data-only API setup import: strings or explicit environment references."""
from __future__ import annotations
import hashlib,json,os,re
from pathlib import Path
from . import user_paths

SCHEMA='quantlab2.setup.v1'
MAX_CONFIG_BYTES=512*1024
MAX_ENV_BYTES=128*1024
ENV_NAME=re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,127}\Z')

def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate setup configuration field')
        result[key]=value
    return result

def parse_document(text):
    if not isinstance(text,str) or len(text.encode('utf-8'))>MAX_CONFIG_BYTES:
        raise ValueError('Setup config must be JSON text of at most 512 KiB')
    try:return json.loads(text.lstrip('\ufeff'),object_pairs_hook=_pairs,
        parse_constant=lambda _:(_ for _ in ()).throw(ValueError('Nonfinite setup configuration')))
    except (json.JSONDecodeError,UnicodeError):raise ValueError('Setup config must contain valid JSON') from None

def parse_env(text):
    if not isinstance(text,str) or len(text.encode('utf-8'))>MAX_ENV_BYTES:
        raise ValueError('Environment file must be text of at most 128 KiB')
    result={}
    for line in text.lstrip('\ufeff').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        if line.startswith('export '):line=line[7:].lstrip()
        if '=' not in line:raise ValueError('Environment file must use NAME=value lines')
        name,value=line.split('=',1);name=name.strip();value=value.strip()
        if not ENV_NAME.fullmatch(name) or name in result:raise ValueError('Invalid or duplicate environment variable name')
        if value.startswith(('"',"'")):
            if len(value)<2 or value[-1]!=value[0]:raise ValueError('Unclosed environment value quote')
            value=value[1:-1]
        if '\x00' in value or '\r' in value or '\n' in value:raise ValueError('Invalid environment value')
        result[name]=value
    return result

def resolve(document,environment):
    if not isinstance(document,dict) or set(document)-{'schema','env_file','sources','entitlement','local_only'} or document.get('schema')!=SCHEMA:
        raise ValueError('Setup config requires schema quantlab2.setup.v1 and supported fields')
    hint=document.get('env_file')
    if hint is not None and (not isinstance(hint,str) or not hint or len(hint)>4096 or any(ord(c)<32 for c in hint)):
        raise ValueError('env_file must be a bounded local filename')
    sources=document.get('sources')
    if not isinstance(sources,list) or len(sources)>250:raise ValueError('Setup config requires a bounded sources list')
    ids=[];connections=[];refs=0;missing=set()
    for item in sources:
        if not isinstance(item,dict) or set(item)-{'source_id','credentials','session_auth'}:
            raise ValueError('Each setup source accepts source_id, credentials and optional session_auth')
        source_id=item.get('source_id')
        if not isinstance(source_id,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,99}',source_id) or source_id in ids:
            raise ValueError('Setup source IDs must be distinct supported identifiers')
        credentials=item.get('credentials',{})
        if not isinstance(credentials,dict) or len(credentials)>40:raise ValueError('Source credentials must be a bounded object')
        resolved={}
        for name,value in credentials.items():
            if not isinstance(name,str) or not ENV_NAME.fullmatch(name):raise ValueError('Invalid credential field name')
            if isinstance(value,dict) and set(value)=={'env'} and isinstance(value['env'],str) and ENV_NAME.fullmatch(value['env']):
                refs+=1;value_name=value['env'];value=environment.get(value_name)
                if not isinstance(value,str) or not value.strip():missing.add(value_name);continue
            if not isinstance(value,str) or len(value)>4096 or any(c in value for c in ('\r','\n','\x00')):
                raise ValueError('Credential values must be strings or {"env":"VARIABLE_NAME"} references')
            resolved[name]=value
        entry={'source_id':source_id,'credentials':resolved,'preserve_credentials':True}
        if 'session_auth' in item:entry['session_auth']=item['session_auth']
        ids.append(source_id);connections.append(entry)
    if missing:raise ValueError('Missing setup environment variables: '+', '.join(sorted(missing)))
    local_only=document.get('local_only',False)
    if type(local_only) is not bool or (not ids and not local_only):
        raise ValueError('Empty sources require local_only:true')
    if local_only and ids:
        raise ValueError('local_only:true requires an empty sources list')
    return {'action':'save','source_ids':ids,'connections':connections,'local_only':local_only,
        'entitlement':document.get('entitlement')},refs

def import_document(service,document,*,env_text=None,environment=None,dry_run=False):
    if type(dry_run) is not bool:raise ValueError('dry_run must be boolean')
    # Browser callers supply env_text explicitly; this function never reads paths.
    variables={} if environment is None else dict(environment)
    if env_text is not None:variables.update(parse_env(env_text))
    body,refs=resolve(document,variables)
    if dry_run:
        from .setup_wizard import _catalog,_selection,_entitlement,_connection_plan
        catalog=_catalog(service);selected=_selection(body['source_ids'],catalog)
        entitlement=_entitlement(body['entitlement']) if selected else None
        for connection in body['connections']:_connection_plan(service,catalog[connection['source_id']],connection,entitlement)
        return {'schema':SCHEMA,'valid':True,'dry_run':True,'source_ids':selected,'source_count':len(selected),'env_references_resolved':refs}
    retained=_retention_plan(service.store.home,document,env_text,variables)
    result=service.setup_wizard(body)
    receipt={'schema':SCHEMA,'source_count':len(body['source_ids']),'env_references_resolved':refs,'files_saved':True}
    try:
        for path,data in retained:
            path.parent.mkdir(parents=True,exist_ok=True)
            _private_new_file(path,data)
    except (OSError,ValueError):
        receipt['files_saved']=False
        receipt['files_warning']='Connections were saved, but private setup copies could not be written. Existing files were retained.'
    return {**result,'config_import':receipt}

def _private_new_file(path,data):
    if path.is_symlink():raise ValueError('Private setup files cannot be links')
    try:
        descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        if not path.is_file() or path.read_bytes()!=data:
            raise ValueError('An existing private setup file differs; it was not replaced') from None
        return
    with os.fdopen(descriptor,'wb') as stream:stream.write(data)


def _retention_plan(home,document,env_text,variables):
    # Keep an editable, self-contained copy of explicitly imported settings.
    retained=dict(document)
    retained.pop('env_file',None)
    references={value['env'] for source in document['sources']
                for value in source.get('credentials',{}).values() if isinstance(value,dict)}
    if env_text is None and references:
        env_text=''.join(name+'="'+variables[name]+'"\n' for name in sorted(references))
    environment=None if env_text is None else env_text.encode('utf-8')
    if environment is not None:retained['env_file']='.env'
    content=(json.dumps(retained,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    identity=hashlib.sha256(content+b'\x00'+(environment or b'')).hexdigest()
    folder=Path(home)/'config'/'imports'/identity
    for parent in (Path(home)/'config',folder.parent,folder):
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ValueError('The private setup folder is occupied by a file or link')
    files=[(folder/'QuantLab2.api-config.json',content)]
    if environment is not None:
        files.append((folder/'.env',environment))
        chosen=Path(home)/'.env'
        if not chosen.exists() and not chosen.is_symlink():
            files.append((chosen,environment))
    for path,data in files:
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_size!=len(data) or path.read_bytes()!=data)):
            raise ValueError('An existing private setup file differs; it was not replaced')
    return files


def _read_env_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_ENV_BYTES:
        raise ValueError('Choose an environment file of at most 128 KiB')
    return path.read_text(encoding='utf-8-sig')


def _has_environment_refs(document):
    if not isinstance(document,dict) or not isinstance(document.get('sources'),list):return False
    for source in document['sources']:
        credentials=source.get('credentials',{}) if isinstance(source,dict) else {}
        if isinstance(credentials,dict) and any(isinstance(value,dict) for value in credentials.values()):return True
    return False


def import_file(service,filename,*,dry_run=False):
    config=Path(filename).expanduser().resolve()
    if not config.is_file() or config.stat().st_size>MAX_CONFIG_BYTES:raise ValueError('Choose a JSON setup config of at most 512 KiB')
    document=parse_document(config.read_text(encoding='utf-8-sig'))
    env_text=None
    chosen=service.store.home/'.env'
    if chosen.exists() or chosen.is_symlink():
        env_text=_read_env_file(chosen)
    elif isinstance(document,dict) and document.get('env_file') is not None:
        hint=document['env_file']
        if not isinstance(hint,str) or not hint or len(hint)>4096:raise ValueError('Invalid env_file filename')
        env_path=Path(hint).expanduser()
        if not env_path.is_absolute():env_path=config.parent/env_path
        env_path=env_path.resolve()
        env_text=_read_env_file(env_path)
    elif _has_environment_refs(document) and (user_paths.ROOT/'.env').is_file():
        env_text=_read_env_file(user_paths.ROOT/'.env')
    return import_document(service,document,env_text=env_text,environment=os.environ,dry_run=dry_run)
