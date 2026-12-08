"""Consistent state backups with verified retained research-runtime recipes.

Docker images are external prerequisites: only their immutable identity receipts
and application-managed replay source/recipes belong in this archive.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile

from .store import canonical,digest

SCHEMA='quantlab2.state-backup.v1'
MAX_MEMBERS=100000
MAX_TOTAL=16*1024**3


def _plain(path,*,directory=False):
    info=path.lstat()
    if path.is_symlink() or getattr(info,'st_file_attributes',0)&0x400 or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise RuntimeError('Backup paths must be regular files/directories without links or reparse points')


def _json(payload):
    def pairs(values):
        result={}
        for key,value in values:
            if key in result:raise ValueError('Duplicate JSON field')
            result[key]=value
        return result
    try:
        result=json.loads(payload,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        if not isinstance(result,dict):raise ValueError()
        canonical(result)
        return result
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise RuntimeError('Backup runtime metadata must be bounded finite JSON') from None


def _metadata(path):
    _plain(path)
    if path.stat().st_size>256*1024:raise RuntimeError('Backup runtime metadata exceeds its bound')
    return _json(path.read_bytes())


def _runtime_files(home):
    from . import runtime_archive
    root=home/'research-runtime'
    if not root.exists():return []
    _plain(root,directory=True)
    paths=[]
    receipt=root/'image-receipt.json'
    if receipt.exists():
        build=_metadata(receipt)
        runtime_archive._identity({'runtime_sha256':'0'*64,'recipe':build.get('recipe'),'image_id':build.get('image_id')})
        if (build.get('schema')!='quantlab2.research-image-build.v1' or build.get('platform')!='linux/amd64'
                or not isinstance(build.get('packages'),dict) or len(build['packages'])>100
                or any(not isinstance(key,str) or not isinstance(value,str) or len(key)>128 or len(value)>128 for key,value in build['packages'].items())):
            raise RuntimeError('Backup research image receipt is invalid')
        paths.append(receipt)
    archives=root/'archives'
    if not archives.exists():return paths
    _plain(archives,directory=True)
    directories=sorted(archives.iterdir())
    if len(directories)>1000:raise RuntimeError('Too many retained research runtime versions for one backup')
    for directory in directories:
        _plain(directory,directory=True)
        if not re.fullmatch(r'[0-9a-f]{64}',directory.name):
            raise RuntimeError('Unexpected retained research-runtime archive path')
        manifest=_metadata(directory/'archive.json')
        identity=runtime_archive._identity(manifest.get('identity',{}))
        if digest(identity)!=directory.name:raise RuntimeError('Retained research runtime directory identity changed')
        runtime_archive._verify(directory,identity)
        expected={'archive.json','research_runtime.py','research-runtime/image-receipt.json',*('recipe/'+name for name in runtime_archive.FILES)}
        actual=set()
        for path in directory.rglob('*'):
            _plain(path,directory=path.is_dir())
            if path.is_file():actual.add(path.relative_to(directory).as_posix())
        if actual!=expected:raise RuntimeError('Unexpected file in retained research-runtime archive')
        paths.extend(directory/name for name in sorted(expected))
    return paths


def _name(value):
    if not isinstance(value,str) or '\\' in value or len(value)>512:raise RuntimeError('Unsafe backup member path')
    parts=PurePosixPath(value).parts
    if not parts or str(PurePosixPath(value))!=value or value.startswith('/') or any(part in {'.','..'} or ':' in part or part.endswith((' ','.')) for part in parts):
        raise RuntimeError('Unsafe backup member path')
    allowed=(value in {'registry.sqlite3','backup-manifest.json','research-runtime/image-receipt.json'}
             or re.fullmatch(r'blobs/[0-9a-f]{64}\.json',value)
             or re.fullmatch(r'engines/[0-9a-f]{64}(?:\.exe|\.py)?',value)
             or re.fullmatch(r'evidence/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+\.json',value)
             or re.fullmatch(r'research-runtime/archives/[0-9a-f]{64}/(?:archive\.json|research_runtime\.py|research-runtime/image-receipt\.json|recipe/(?:Dockerfile|requirements\.direct|requirements-linux-amd64\.lock|image\.json|sql_runner\.py))',value))
    if not allowed:raise RuntimeError('Unexpected backup member scope')
    return value


def _stream_hash(stream):
    checksum=hashlib.sha256();size=0
    while chunk:=stream.read(1024*1024):
        checksum.update(chunk);size+=len(chunk)
        if size>MAX_TOTAL:raise RuntimeError('Backup member exceeds its byte limit')
    return checksum.hexdigest(),size


def _verify_zip(archive):
    entries=archive.infolist()
    if len(entries)>MAX_MEMBERS or sum(item.file_size for item in entries)>MAX_TOTAL:
        raise RuntimeError('Backup exceeds its member or byte limit')
    names=set()
    for item in entries:
        _name(item.filename)
        if item.filename.casefold() in names or item.is_dir() or stat.S_ISLNK(item.external_attr>>16):
            raise RuntimeError('Backup contains duplicate paths, links or directory records')
        names.add(item.filename.casefold())
    if 'backup-manifest.json' not in names:raise RuntimeError('Backup manifest is missing')
    metadata=archive.getinfo('backup-manifest.json')
    if metadata.file_size>16*1024*1024:raise RuntimeError('Backup manifest exceeds its bound')
    manifest=_json(archive.read(metadata))
    if manifest.get('schema')!=SCHEMA or digest({k:v for k,v in manifest.items() if k!='receipt_hash'})!=manifest.get('receipt_hash'):
        raise RuntimeError('Backup manifest integrity failure')
    members=manifest.get('members')
    if not isinstance(members,dict) or set(members)!={item.filename for item in entries if item.filename!='backup-manifest.json'} or 'registry.sqlite3' not in members:
        raise RuntimeError('Backup member inventory differs from its manifest')
    for name,identity in members.items():
        if not isinstance(identity,dict) or set(identity)!={'sha256','bytes'} or type(identity['bytes']) is not int or not re.fullmatch(r'[0-9a-f]{64}',str(identity['sha256'])):
            raise RuntimeError('Invalid backup member identity')
        with archive.open(name) as stream:checksum,size=_stream_hash(stream)
        if identity!={'sha256':checksum,'bytes':size}:raise RuntimeError('Backup member integrity failure')
        if name.startswith(('blobs/','engines/')) and checksum!=Path(name).stem:
            raise RuntimeError('Backup content-addressed member identity failure')
    runtime=[name for name in members if name.startswith('research-runtime/')]
    if runtime:
        # Verify the bytes retained in the ZIP, not only the source paths: source
        # changes during backup must not produce a self-consistent bad archive.
        with tempfile.TemporaryDirectory(prefix='quantlab-backup-runtime-') as folder:
            root=Path(folder)
            for name in runtime:
                target=root.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(name) as source,target.open('xb') as output:shutil.copyfileobj(source,output,1024*1024)
            verified={path.relative_to(root).as_posix() for path in _runtime_files(root)}
            if verified!=set(runtime):raise RuntimeError('Backup runtime member inventory is incomplete')
    return manifest


def create(store,destination):
    """Create a verified new ZIP; errors leave an existing destination untouched."""
    home=Path(store.home);_plain(home,directory=True)
    destination=Path(destination).absolute()
    _plain(destination.parent,directory=True)
    if destination.exists() or destination.is_symlink():raise FileExistsError('Backup destination already exists')
    runtime=_runtime_files(home)
    paths=[]
    for directory in ('blobs','engines'):
        root=home/directory;_plain(root,directory=True)
        paths.extend(path for path in sorted(root.iterdir()) if not path.name.startswith('.'))
    evidence=home/'evidence'
    if evidence.exists():
        _plain(evidence,directory=True)
        for directory in sorted(evidence.iterdir()):
            _plain(directory,directory=True)
            paths.extend(sorted(directory.glob('*.json')))
    paths.extend(runtime)
    for path in paths:
        _name(path.relative_to(home).as_posix());_plain(path)
    temporary=destination.parent/('.quantlab-backup-'+uuid.uuid4().hex+'.tmp')
    try:
        with tempfile.TemporaryDirectory(prefix='quantlab-backup-') as folder:
            snapshot=Path(folder)/'registry.sqlite3'
            with store.connect() as source,closing(sqlite3.connect(snapshot)) as target:source.backup(target)
            members={}
            with zipfile.ZipFile(temporary,'x',zipfile.ZIP_DEFLATED) as archive:
                for path,name in [(snapshot,'registry.sqlite3'),*((path,path.relative_to(home).as_posix()) for path in paths)]:
                    with path.open('rb') as stream:checksum,size=_stream_hash(stream)
                    archive.write(path,name)
                    members[name]={'sha256':checksum,'bytes':size}
                manifest={'schema':SCHEMA,'members':members,'external_prerequisites':['Exact retained Docker image IDs are required for offline script replay; image binaries are not included.']}
                manifest['receipt_hash']=digest(manifest)
                archive.writestr('backup-manifest.json',canonical(manifest))
            # Validate both the byte inventory and runtime source seals after the
            # actual reads, before publishing the ZIP under its final name.
            _runtime_files(home)
            with zipfile.ZipFile(temporary) as archive:_verify_zip(archive)
            os.link(temporary,destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {'backup':str(destination.resolve()),'verified':True,'manifest_hash':manifest['receipt_hash'],
            'runtime_files':len(runtime),'note':'DPAPI credentials restore only for the same Windows account/machine; reconfigure keys on other machines. Docker images remain external prerequisites.'}


def restore(archive_path,destination):
    """Verify and restore into a new directory; never overwrite an existing state."""
    archive_path=Path(archive_path);_plain(archive_path)
    destination=Path(destination).absolute();_plain(destination.parent,directory=True)
    if destination.exists() or destination.is_symlink():raise FileExistsError('Restore destination already exists')
    temporary=destination.parent/('.quantlab-restore-'+uuid.uuid4().hex)
    temporary.mkdir(exist_ok=False)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            manifest=_verify_zip(archive)
            for name in manifest['members']:
                target=temporary.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(name) as source,target.open('xb') as output:shutil.copyfileobj(source,output,1024*1024)
        _runtime_files(temporary)
        with closing(sqlite3.connect(temporary/'registry.sqlite3')) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Restored SQLite integrity failure')
        temporary.rename(destination)
    finally:
        if temporary.exists():shutil.rmtree(temporary)
    return {'restored':str(destination.resolve()),'verified':True,'manifest_hash':manifest['receipt_hash'],
            'note':'Docker images are not restored; exact retained image IDs must still be available.'}
