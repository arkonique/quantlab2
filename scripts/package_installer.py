"""Bundle the verified portable release in a Windows IExpress installer.

Build syntax: https://ss64.com/nt/iexpress.html
The payload contains no local setup configuration, environment or user state.
"""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import __version__

def main():
    if os.name!='nt':raise RuntimeError('Build this installer on Windows')
    archive=ROOT/'releases'/f'QuantLab2-{__version__}-windows-x64.zip'
    expected=archive.with_suffix('.zip.sha256').read_text().split()[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:raise RuntimeError('Release archive checksum differs')
    staging=ROOT/'build'/f'installer-{__version__}'
    staging.mkdir(parents=True,exist_ok=True)
    target=ROOT/'releases'/f'QuantLab2-{__version__}-setup.exe'
    if target.exists():raise RuntimeError('Installer exists; releases are immutable')
    files=[archive.name,'Install-QuantLab2.ps1','install_user.py','install_cpp_libs.py','install.cmd']
    for source,name in [(archive,files[0]),(ROOT/files[1],files[1]),(ROOT/'scripts'/files[2],files[2]),(ROOT/'scripts'/files[3],files[3])]:
        shutil.copyfile(source,staging/name)
    (staging/'install.cmd').write_text('@echo off\r\npowershell.exe -NoProfile -STA -File "%~dp0Install-QuantLab2.ps1" -Archive "%~dp0'+archive.name+'"\r\nexit /b %errorlevel%\r\n',encoding='ascii')
    lines=['[Version]','Class=IEXPRESS','SEDVersion=3','[Options]',
        'PackagePurpose=InstallApp','ShowInstallProgramWindow=1','HideExtractAnimation=0',
        'UseLongFileName=1','InsideCompressed=1','CAB_FixedSize=0','CAB_ResvCodeSigning=0',
        'RebootMode=N','InstallPrompt=','DisplayLicense=','FinishMessage=',
        'TargetName='+str(target),'FriendlyName=QuantLab2 '+__version__+' Setup',
        'AppLaunched=cmd.exe /c install.cmd','PostInstallCmd=<None>',
        'AdminQuietInstCmd=','UserQuietInstCmd=','SourceFiles=SourceFiles','[Strings]']
    lines += [f'FILE{i}="{name}"' for i,name in enumerate(files)]
    lines += ['[SourceFiles]','SourceFiles0='+str(staging)+'\\','[SourceFiles0]']
    lines += [f'%FILE{i}%=' for i in range(len(files))]
    sed=staging/'installer.sed';sed.write_text('\r\n'.join(lines)+'\r\n',encoding='ascii')
    program=Path(os.environ['WINDIR'])/'System32'/'iexpress.exe'
    result=subprocess.run([str(program),'/N','/Q',str(sed)],cwd=staging,timeout=180)
    if result.returncode or not target.is_file():raise RuntimeError('IExpress build failed')
    sha=hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix('.exe.sha256').write_text(sha+'  '+target.name+'\n',encoding='ascii')
    report={'installer':target.name,'sha256':sha,'bytes':target.stat().st_size,
        'portable_release_sha256':expected,'payloads':{name:hashlib.sha256((staging/name).read_bytes()).hexdigest() for name in files},
        'authenticode_signed':False}
    target.with_suffix('.exe.manifest.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
