"""Offline Windows release build; retains every earlier version and development EXE."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def copy_text(source,target):
    data=source.read_bytes()
    try:data.decode('utf-8-sig')
    except UnicodeDecodeError:
        # Some Windows text providers expose decoded text through the search API.
        # Never ship an unreadable container as a license/document.
        result=subprocess.run(['rg','--no-heading','--no-filename','^',str(source)],stdout=subprocess.PIPE,check=True)
        data=result.stdout.decode('utf-8').replace('\r','').encode('utf-8')
    target.write_bytes(data)


def main():
    os.chdir(ROOT)
    version=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
    if not version or any(c not in '0123456789.' for c in version):raise ValueError('Expected a numeric release version')
    if struct.calcsize('P')!=8 or sys.platform!='win32':raise RuntimeError('Windows x64 Python required')
    out=ROOT/'local'/f'release-v{version}';out.mkdir(parents=True,exist_ok=True)
    audit=out/'audit';audit.mkdir(exist_ok=True)
    archive=out/f'PbModbusStudio-v{version}-Windows-x64.zip'
    if archive.exists():raise FileExistsError('Release ZIP exists; preserve it before rebuilding')
    dependencies={}
    for line in (ROOT/'requirements-lock.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'):continue
        name,expected=line.split('==');actual=importlib.metadata.version(name)
        if actual!=expected:raise RuntimeError(f'Locked dependency mismatch: {name} {actual} != {expected}')
        dependencies[name]=actual
    (audit/'dependencies.json').write_text(json.dumps(dependencies,indent=2),encoding='utf-8')
    env={**os.environ,'PYTHONIOENCODING':'utf-8'}
    commands=[('tests-final.txt',[sys.executable,'-B','tests/run_offline.py']),
              ('build.txt',[sys.executable,'-B','-m','PyInstaller','--noconfirm','--clean','--windowed','--onefile','--name','PbModbusStudio','--version-file',str(ROOT/'version_info.txt'),'--distpath',str(out/'package'),'--workpath',str(out/'build'),'--specpath',str(out),'main.py'])]
    for name,command in commands:
        result=subprocess.run(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (audit/name).write_bytes(result.stdout)
        if result.returncode:raise RuntimeError(f'{name} failed; see local release audit')
    package=out/'package'
    allow={'README.md':'README.md','LICENSE':'LICENSE','VERSION':'VERSION','THIRD_PARTY_NOTICES.md':'THIRD_PARTY_NOTICES.md','docs/user-guide.md':'docs/user-guide.md','docs/releases/v1.2.0.md':'RELEASE_NOTES.md'}
    for source,destination in allow.items():
        target=package/destination;target.parent.mkdir(parents=True,exist_ok=True);copy_text(ROOT/source,target)
    for source in sorted((ROOT/'docs/licenses').rglob('*')):
        if source.is_file():
            target=package/'docs/licenses'/source.relative_to(ROOT/'docs/licenses');target.parent.mkdir(parents=True,exist_ok=True);copy_text(source,target)
    files=sorted(p for p in package.rglob('*') if p.is_file() and p.name!='SHA256SUMS.txt')
    # Reject stale or unexpected files rather than incorporating local artifacts.
    approved=set(allow.values())|{'PbModbusStudio.exe'}
    for path in files:
        name=path.relative_to(package).as_posix()
        if name not in approved and not name.startswith('docs/licenses/'):raise RuntimeError(f'Unexpected package file: {name}')
    sums=''.join(f'{digest(p)}  {p.relative_to(package).as_posix()}\n' for p in files)
    (package/'SHA256SUMS.txt').write_text(sums,encoding='ascii')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(p for p in package.rglob('*') if p.is_file()):z.write(path,archive.stem+'/'+path.relative_to(package).as_posix())
    (out/'SHA256SUMS.txt').write_text(f'{digest(archive)}  {archive.name}\n{digest(package/"PbModbusStudio.exe")}  package/PbModbusStudio.exe\n',encoding='ascii')
    print(json.dumps(dict(version=version,zip=str(archive),zip_sha256=digest(archive),exe_bytes=(package/'PbModbusStudio.exe').stat().st_size,exe_sha256=digest(package/'PbModbusStudio.exe')),indent=2))

if __name__=='__main__':main()
