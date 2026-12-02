"""Make native Mac dependency paths relative and re-sign local binaries ad hoc.

Build tooling only. Never starts model inference. --package repairs a verified
build archive and rewrites its receipt after version/device smoke checks.
"""
from pathlib import Path
import argparse,hashlib,json,os,shutil,struct,subprocess,tempfile,zipfile
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def commands(p):
    with p.open('rb') as f:data=f.read(65536)
    if data[:4]!=bytes.fromhex('cffaedfe'):return [],[]
    count=struct.unpack_from('<I',data,16)[0];offset=32;dependencies=[];rpaths=[]
    assert count<2048
    for _ in range(count):
        cmd,size=struct.unpack_from('<II',data,offset);assert size>=8
        if cmd in (12,0x80000018,0x8000001f,0x80000023,0x8000001c):
            start=offset+struct.unpack_from('<I',data,offset+8)[0]
            value=data[start:data.index(b'\0',start)].decode()
            (rpaths if cmd==0x8000001c else dependencies).append(value)
        offset+=size
    return dependencies,rpaths
def relocate(folder):
    for p in sorted(folder.iterdir()):
        dependencies,rpaths=commands(p)
        if not dependencies and not rpaths:continue
        for dep in dependencies:
            assert dep.startswith(('@rpath/','@loader_path/','/usr/lib/','/System/Library/')), (p.name,'nonportable dependency',dep)
            if dep.startswith(('@rpath/','@loader_path/')):assert (folder/Path(dep).name).is_file(),(p.name,dep)
        have='@loader_path' in rpaths
        for old in rpaths:
            if old=='@loader_path':continue
            command=['install_name_tool','-delete_rpath',old] if have else ['install_name_tool','-rpath',old,'@loader_path']
            subprocess.run([*command,str(p)],check=True);have=True
        if any(dep.startswith('@rpath/') for dep in dependencies) and not have:
            subprocess.run(['install_name_tool','-add_rpath','@loader_path',str(p)],check=True)
        subprocess.run(['codesign','--force','--sign','-',str(p)],check=True)
        assert all(path=='@loader_path' for path in commands(p)[1])
def package(source,output):
    with tempfile.TemporaryDirectory(prefix='portalai-mac-portability-') as temporary:
        folder=Path(temporary)/'portable';folder.mkdir()
        with zipfile.ZipFile(source) as archive:
            receipt=json.loads(archive.read('build-receipt.json'));expected={r['path']:r for r in receipt['files']}
            for name in archive.namelist():
                assert Path(name).name==name
                data=archive.read(name)
                if name in expected:assert len(data)==expected[name]['bytes'] and hashlib.sha256(data).hexdigest()==expected[name]['sha256']
                (folder/name).write_bytes(data)
        relocate(folder);exe=folder/'llama-server';exe.chmod(0o755)
        env={k:v for k,v in os.environ.items() if not k.startswith('DYLD_')}
        for option in ('--version','--list-devices'):
            print('Portable startup check: '+option,flush=True)
            # Intel CI hosts can spend minutes loading/scoring CPU variants.
            # This runs on the target build host and never opens model weights.
            subprocess.run([str(exe),option],cwd=temporary,env=env,check=True,timeout=300)
        receipt.update(relative_runtime_paths=True,portable_directory_smoke_tested=True,
            physical_gpu_inference_tested=False,
            files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(folder.iterdir()) if p.name!='build-receipt.json'])
        (folder/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
        with zipfile.ZipFile(output,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
            for p in sorted(folder.iterdir()):archive.write(p,p.name)
        Path(str(output)+'.sha256').write_text(sha(output)+'  '+output.name+'\n',encoding='utf-8')
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--directory',type=Path);parser.add_argument('--package',type=Path);parser.add_argument('--output',type=Path)
    a=parser.parse_args()
    if a.directory:relocate(a.directory)
    else:package(a.package,a.output)
