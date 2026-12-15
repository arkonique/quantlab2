param([string]$Python = 'python', [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')][string]$Version, [ValidatePattern('^[0-9a-f]{40}$')][string]$SourceCommit)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Version = if ($Version) { $Version } else { (& $Python -E -s -c 'from quantlab import __version__; print(__version__)').Trim() }
if ($Version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw 'A numeric release version is required.' }
if (-not $SourceCommit) { $SourceCommit = (& git -C $projectRoot rev-parse HEAD).Trim() }
if ($SourceCommit -notmatch '^[0-9a-f]{40}$') { throw 'A source commit is required.' }
$release = Join-Path $projectRoot ("releases\QuantLab2-$Version-windows-x64.zip")
$output = Join-Path $projectRoot ("releases\QuantLab2.Windows.$Version.nupkg")
if ((Test-Path -LiteralPath $output) -or (Test-Path -LiteralPath ($output + '.sha256'))) { throw 'Existing package artifacts are preserved.' }
$toolDirectory = Join-Path $projectRoot 'build\nuget-tools'
New-Item -ItemType Directory -Path $toolDirectory -Force | Out-Null
$nuget = Join-Path $toolDirectory 'nuget.exe'
$toolUrl = 'https://dist.nuget.org/win-x86-commandline/latest/nuget.exe'
if (-not (Test-Path -LiteralPath $nuget)) { Invoke-WebRequest -Uri $toolUrl -OutFile $nuget }
$signature = Get-AuthenticodeSignature -LiteralPath $nuget
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') { throw 'NuGet CLI must have a valid Microsoft signature.' }
[ordered]@{source=$toolUrl; version=(Get-Item -LiteralPath $nuget).VersionInfo.FileVersion; sha256=(Get-FileHash -LiteralPath $nuget -Algorithm SHA256).Hash.ToLowerInvariant(); signature_status=$signature.Status.ToString(); signer=$signature.SignerCertificate.Subject} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $toolDirectory 'verified-tool.json') -Encoding UTF8
$stage = Join-Path $projectRoot ('build\nuget-' + $Version + '-' + [Guid]::NewGuid().ToString('N'))
$prepare = @'
import hashlib,json,sys,zipfile
from pathlib import Path,PurePosixPath
release,stage=map(Path,sys.argv[1:3]);version=sys.argv[3];sha=hashlib.sha256(release.read_bytes()).hexdigest()
assert release.with_suffix('.zip.sha256').read_text().split()[0].lower()==sha
assert release.name=='QuantLab2-'+version+'-windows-x64.zip'
stage.mkdir();payload=stage/'payload';payload.mkdir()
with zipfile.ZipFile(release) as archive:
 assert archive.testzip() is None
 manifest=json.loads(archive.read('QuantLab2/MANIFEST.sha256.json'))
 assert len(manifest)>0
 assert ('__version__ = \"'+version+'\"') in archive.read('QuantLab2/quantlab/__init__.py').decode()
 assert set(archive.namelist())=={'QuantLab2/'+name for name in manifest}|{'QuantLab2/MANIFEST.sha256.json'}
 for item in archive.infolist():
  path=PurePosixPath(item.filename)
  assert not path.is_absolute() and '..' not in path.parts and '\\' not in item.filename and ':' not in item.filename
  value=archive.read(item);relative=item.filename.removeprefix('QuantLab2/')
  if relative in manifest:assert hashlib.sha256(value).hexdigest()==manifest[relative]
  target=payload.joinpath(*path.parts);target.parent.mkdir(parents=True,exist_ok=True)
  with target.open('xb') as stream:stream.write(value)
'@
$prepare | & $Python -E -s -X utf8 - $release $stage $Version
if ($LASTEXITCODE -ne 0) { throw 'Final release validation failed.' }
$payload = Join-Path $stage 'payload\QuantLab2'
$packed = Join-Path $stage 'packed'
New-Item -ItemType Directory -Path $packed | Out-Null
$properties = 'PayloadRoot={0};PackageReadme={1};PackageVersion={2};SourceCommit={3}' -f $payload,(Join-Path $PSScriptRoot 'README.md'),$Version,$SourceCommit
& $nuget pack (Join-Path $PSScriptRoot 'QuantLab2.Windows.nuspec') -OutputDirectory $packed -NoDefaultExcludes -NonInteractive -ForceEnglishOutput -Deterministic -DeterministicTimestamp '2026-12-08T03:44:41Z' -Properties $properties
if ($LASTEXITCODE -ne 0) { throw 'NuGet pack failed.' }
$candidate = Join-Path $packed ("QuantLab2.Windows.$Version.nupkg")
$verify = @'
import hashlib,sys,zipfile
from pathlib import Path
release,candidate,readme,output=map(Path,sys.argv[1:])
with zipfile.ZipFile(release) as original,zipfile.ZipFile(candidate) as package:
 assert package.testzip() is None
 # NuGet reserves .nuspec for its canonical root manifest. This nested build
 # template stays in the portable source ZIP; it is not application runtime.
 omitted='QuantLab2/packaging/nuget/QuantLab2.Windows.nuspec'
 assert omitted in original.namelist()
 payload=[name for name in original.namelist() if name!=omitted]
 assert [name for name in package.namelist() if name.lower().endswith('.nuspec')]==['QuantLab2.Windows.nuspec']
 expected={'tools/'+name for name in payload}
 assert {name for name in package.namelist() if name.startswith('tools/QuantLab2/')}==expected
 for name in payload:assert package.read('tools/'+name)==original.read(name)
 assert package.read('README.md')==readme.read_bytes()
 assert not any(name.lower() in {'tools/init.ps1','tools/install.ps1','tools/uninstall.ps1'} for name in package.namelist())
with output.open('xb') as stream:stream.write(candidate.read_bytes())
checksum=hashlib.sha256(output.read_bytes()).hexdigest()+'  '+output.name+'\n'
with Path(str(output)+'.sha256').open('x',encoding='ascii') as stream:stream.write(checksum)
print(checksum.strip())
'@
$verify | & $Python -E -s -X utf8 - $release $candidate (Join-Path $PSScriptRoot 'README.md') $output
if ($LASTEXITCODE -ne 0) { throw 'NuGet payload verification failed.' }
Write-Output 'Built the immutable local NuGet artifact; registry publication is separate.'
