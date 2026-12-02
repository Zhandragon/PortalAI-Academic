"""Reproducible build of PortalAI's independently written cache and native core.

Run on the target OS/architecture. Models are never included in this runtime.
"""
import argparse,hashlib,json,os,platform,shutil,subprocess,tarfile,urllib.request,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent

def run(*args,**kwargs):subprocess.run(list(map(str,args)),check=True,**kwargs)
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--work',type=Path,required=True)
    args=parser.parse_args();work=args.work.resolve();work.mkdir(parents=True,exist_ok=True)
    pin=json.loads((HERE/'upstream.json').read_text())
    source=work/'llama.cpp'
    if not source.exists():run('git','clone','--filter=blob:none','--no-checkout','https://github.com/ggml-org/llama.cpp.git',source)
    run('git','checkout','--detach',pin['commit'],cwd=source)
    run(os.sys.executable,HERE/'apply_to_upstream.py',source)
    run('cmake','-S',HERE,'-B',work/'policy-test','-DCMAKE_BUILD_TYPE=Release')
    run('cmake','--build',work/'policy-test','--config','Release','--parallel','3')
    run('ctest','--test-dir',work/'policy-test','-C','Release','--output-on-failure')
    system=platform.system();machine=platform.machine().lower()
    name=('Mac' if system=='Darwin' else system)+'-'+('arm64' if machine in ('arm64','aarch64') else 'x64')
    build=work/'build'
    options=['-DCMAKE_BUILD_TYPE=Release','-DGGML_NATIVE=OFF','-DGGML_BACKEND_DL=ON',
        '-DGGML_CUDA=OFF','-DGGML_VULKAN=OFF','-DGGML_OPENMP=OFF','-DLLAMA_CURL=OFF','-DLLAMA_OPENSSL=OFF',
        '-DLLAMA_BUILD_TESTS=OFF','-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_BUILD_SERVER=ON',
        '-DGGML_METAL='+('ON' if system=='Darwin' else 'OFF')]
    if machine in ('x86_64','amd64'):options+=['-DGGML_CPU_ALL_VARIANTS=ON']
    if system=='Darwin':options+=['-DCMAKE_OSX_DEPLOYMENT_TARGET=13.0','-DGGML_METAL_EMBED_LIBRARY=ON']
    run('cmake','-S',source,'-B',build,*options)
    run('cmake','--build',build,'--config','Release','--target','llama-server','portalai-expert-contract','--parallel','3')
    output=work/name;output.mkdir(exist_ok=True)
    bins=build/'bin';bins=bins/'Release' if (bins/'Release').exists() else bins
    for path in bins.iterdir():
        if path.is_file() and (path.name.startswith('llama-server') or path.suffix in ('.dll','.dylib','.metallib') or '.so' in path.name):
            shutil.copy2(path,output/path.name)
    if system=='Linux':
        # Only the math backends and CUDA redistributables are taken from the
        # exact matching upstream release. Our llama cache/core stay intact.
        for asset in pin['assets']:
            if not asset['name'].endswith(('ubuntu-vulkan-x64.tar.gz','ubuntu-cuda-12.8-x64.tar.gz')):continue
            archive=work/asset['name']
            if not archive.exists():urllib.request.urlretrieve(asset['url'],archive)
            assert archive.stat().st_size==asset['bytes'] and digest(archive)==asset['sha256']
            with tarfile.open(archive) as tar:
                for member in tar.getmembers():
                    name_only=Path(member.name).name
                    if not name_only.startswith(('libggml-cuda.','libggml-vulkan.','libcublas.','libcublasLt.','libcudart.')):continue
                    if not(member.isfile() or member.issym() or member.islnk()):continue
                    stream=tar.extractfile(member)
                    if stream:
                        with stream,(output/name_only).open('wb') as dest:shutil.copyfileobj(stream,dest)
    if system=='Windows':
        for asset in pin['assets']:
            if '-bin-win-' not in asset['name']:continue
            archive=work/asset['name']
            if not archive.exists():urllib.request.urlretrieve(asset['url'],archive)
            assert archive.stat().st_size==asset['bytes'] and digest(archive)==asset['sha256']
            with zipfile.ZipFile(archive) as bundle:
                for member in bundle.namelist():
                    name_only=Path(member).name
                    if not name_only.lower().startswith(('ggml-cuda.','ggml-vulkan.','cublas','cudart','vulkan-1.','concrt140','msvcp140','vcruntime140')):continue
                    if not name_only.lower().endswith('.dll'):continue
                    with bundle.open(member) as src,(output/name_only).open('wb') as dst:shutil.copyfileobj(src,dst)
    shutil.copyfile(source/'LICENSE',output/'llama-LICENSE.txt')
    shutil.copyfile(HERE.parent/'LICENSE',output/'PortalAI-LICENSE.txt')
    contract_exe=output/('portalai-expert-contract.exe' if system=='Windows' else 'portalai-expert-contract')
    shutil.copy2(bins/contract_exe.name,contract_exe)
    if system=='Darwin':
        # A successful run inside the build tree can conceal absolute rpaths.
        # Make every packaged Mach-O resolve its peers beside itself.
        run(os.sys.executable,HERE/'relocate_macos.py','--directory',output)
    # Record direct execution on the target OS; GPU availability is separate.
    exe=output/('llama-server.exe' if system=='Windows' else 'llama-server')
    if system!='Windows':exe.chmod(0o755)
    env=dict(os.environ)
    if system=='Linux':env['LD_LIBRARY_PATH']=str(output)
    version=subprocess.run([str(exe),'--version'],capture_output=True,text=True,env=env,check=True)
    devices=subprocess.run([str(exe),'--list-devices'],capture_output=True,text=True,env=env,check=True)
    contract=subprocess.run([str(contract_exe)],capture_output=True,text=True,env=env)
    print(contract.stdout,flush=True);print(contract.stderr,flush=True)
    contract.check_returncode()
    contract_exe.unlink()
    receipt={'system':system,'machine':machine,'upstream':pin['commit'],'cache_policy_tests':True,
        'version':version.stdout+version.stderr,'devices':devices.stdout+devices.stderr,
        'expert_arithmetic_contract':contract.stdout+contract.stderr,
        'physical_gpu_inference_tested':False,'generation':2,'status':'experimental-opt-in',
        'features':['adaptive-gpu-ram-cache','bounded-async-prefetch','separate-prefill','cpu-gpu-experts','verified-mtp'],
        'files':[
            {'path':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(output.iterdir()) if p.is_file()]}
    (output/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    archive=work/('PortalAI-NativeStreaming-'+name+'.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as dest:
        for p in sorted(output.iterdir()):dest.write(p,p.name)
    Path(str(archive)+'.sha256').write_text(digest(archive)+'  '+archive.name+'\n')
    print(archive)

if __name__=='__main__':main()
