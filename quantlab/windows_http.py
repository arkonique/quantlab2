"""Bounded public SNB downloads using Windows' certificate-validating transport.

The Windows chain builder can retrieve valid intermediate certificates that are
absent from this machine's OpenSSL chain. Certificate verification stays enabled;
redirects, credentials, arbitrary hosts and insecure certificate flags are absent.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import parse_qs,urlsplit

from .connectors import ConnectorError

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
_SCRIPT=r'''
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.UTF8Encoding]::new($false)
$inputData=[Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Net.Http
$handler=[Net.Http.HttpClientHandler]::new()
$handler.AllowAutoRedirect=$false
$client=[Net.Http.HttpClient]::new($handler)
$client.Timeout=[TimeSpan]::FromSeconds([int]$inputData.timeout)
$client.DefaultRequestHeaders.UserAgent.ParseAdd('QuantLab2/0.7 (public-data research)')
try {
    $response=$client.GetAsync([string]$inputData.url,[Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
    if (-not $response.IsSuccessStatusCode) {
        [Console]::Write((@{status=[int]$response.StatusCode;error='HTTP status'}|ConvertTo-Json -Compress));exit 0
    }
    $length=$response.Content.Headers.ContentLength
    if ($null -ne $length -and $length -gt [int]$inputData.max_bytes) {throw 'Response too large'}
    $stream=$response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
    $memory=[IO.MemoryStream]::new();$buffer=[byte[]]::new(65536)
    while (($count=$stream.Read($buffer,0,$buffer.Length)) -gt 0) {
        if ($memory.Length+$count -gt [int]$inputData.max_bytes) {throw 'Response too large'}
        $memory.Write($buffer,0,$count)
    }
    [Console]::Write((@{status=200;base64=[Convert]::ToBase64String($memory.ToArray())}|ConvertTo-Json -Compress))
} catch {
    [Console]::Write((@{status=0;error='Certificate-validating public download failed'}|ConvertTo-Json -Compress))
} finally {$client.Dispose();$handler.Dispose()}
'''


def get_public_bytes(url,*,max_bytes=8*1024*1024,timeout=30):
    parts=urlsplit(url)
    if parts.scheme!='https' or parts.hostname!='data.snb.ch' or parts.port not in (None,443) or parts.username or parts.password or parts.fragment:
        raise ValueError('Native transport is restricted to public SNB HTTPS data')
    if parts.path not in {'/api/cube/zirepo/data/csv/en','/api/cube/zirepo/data/json/en','/api/cube/zirepo/dimensions/en'}:
        raise ValueError('Use a declared public SNB reference-rate resource')
    query=parse_qs(parts.query,keep_blank_values=True)
    if set(query)-{'dimSel','fromDate','toDate'} or any(len(v)!=1 or len(v[0])>100 for v in query.values()):
        raise ValueError('Unexpected public SNB query controls')
    if type(max_bytes) is not int or not 1<=max_bytes<=32*1024*1024 or type(timeout) is not int or not 1<=timeout<=60:
        raise ValueError('Choose bounded native HTTP limits')
    if os.name!='nt':raise ConnectorError('Native Windows certificate transport is unavailable on this host')
    shell=shutil.which('pwsh') or shutil.which('powershell')
    if not shell:raise ConnectorError('Windows PowerShell is required for this public certificate-validating download')
    payload=json.dumps({'url':url,'max_bytes':max_bytes,'timeout':timeout})
    try:
        result=subprocess.run([shell,'-NoProfile','-NonInteractive','-Command',_SCRIPT],input=payload,
            capture_output=True,text=True,encoding='utf-8',timeout=timeout+15,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode or len(result.stdout)>max_bytes*2+4096:raise ConnectorError('Bounded public SNB download failed')
        response=json.loads(result.stdout.lstrip('\ufeff'))
        if response.get('status')!=200:raise ConnectorError('Public SNB download failed with verified transport; HTTP '+str(response.get('status',0)))
        raw=base64.b64decode(response['base64'],validate=True)
        if len(raw)>max_bytes:raise ConnectorError('Public SNB response exceeds its size bound')
        return raw
    except (OSError,subprocess.SubprocessError,ValueError,KeyError) as exc:
        raise ConnectorError('Certificate-validating public SNB download failed; check source access and Windows trust configuration') from None
