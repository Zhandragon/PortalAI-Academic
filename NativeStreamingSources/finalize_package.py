"""Add pinned portable support files to a native build, without loading a model.

Usage: python finalize_package.py RAW_PACKAGE.zip --work SAME_DRIVE_FOLDER
RAW_PACKAGE is produced by build_portable.py on the intended OS/architecture.
"""
from pathlib import Path
import argparse,hashlib,json,shutil,stat,urllib.request,zipfile
HERE=Path(__file__).resolve().parent
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def finalize(source,work):
    work.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(source) as archive:
        receipt=json.loads(archive.read('build-receipt.json'))
        system=receipt['system'];machine=receipt['machine'].lower()
        name=('Mac' if system=='Darwin' else system)+'-'+('arm64' if machine in ('arm64','aarch64') else 'x64')
        pin=json.loads((HERE/'upstream.json').read_text(encoding='utf-8'))
        assert receipt['upstream']==pin['commit']
        assert receipt['generation']==2 and not receipt['physical_gpu_inference_tested']
        stage=work/('package-'+name);stage.mkdir(exist_ok=False)
        expected={r['path']:r for r in receipt['files']}
        assert set(archive.namelist())==set(expected)|{'build-receipt.json'}
        for item in archive.infolist():
            assert Path(item.filename).name==item.filename
            target=stage/item.filename
            with archive.open(item) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024**2)
            if item.filename in expected:
                row=expected[item.filename];assert target.stat().st_size==row['bytes'] and sha(target)==row['sha256']
    pins=json.loads((HERE/'runtime_support.json').read_text(encoding='utf-8'));support=pins.get(name)
    added_support=[]
    if support:
        prior=work/('support-'+support['sha256']+'.zip')
        if not prior.exists():urllib.request.urlretrieve(support['url'],prior)
        assert prior.stat().st_size==support['bytes'] and sha(prior)==support['sha256']
        with zipfile.ZipFile(prior) as archive:
            for row in support['members']:
                target=stage/row['path']
                # Matching b12973 CUDA libraries in the verified native package
                # take precedence over legacy support redistributables.
                if target.exists():continue
                with archive.open(row['path']) as src,target.open('wb') as dst:shutil.copyfileobj(src,dst,1024**2)
                assert target.stat().st_size==row['bytes'] and sha(target)==row['sha256']
                added_support.append(row)
    notices='PortalAI Qwen4 streaming: independent GPL-3.0 source in NativeStreamingSources.\nllama.cpp / ggml: MIT; revision '+pin['commit']+'.\nNo Maya or PolyStrata code, runtime, dependency or license is included.\n'
    if support:notices+='CUDA and cuBLAS: NVIDIA-CUDA-EULA.html. GPU plugins match upstream '+pin['tag']+'.\n'
    if system=='Windows':notices+='LLVM OpenMP: LICENSE-LLVM-OpenMP. Microsoft runtime terms: https://visualstudio.microsoft.com/license-terms/vs2022-cruntime/ .\n'
    (stage/'ThirdParty-Notices.txt').write_text(notices,encoding='utf-8')
    receipt.update(support_archive=support,support_files=added_support,qwen4_inference_acceptance=False,
        qwen4_mtp_enabled=False,performance_measured=False,
        files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(stage.iterdir()) if p.name!='build-receipt.json'])
    (stage/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    output=work/('PortalAI-NativeQwen4-'+name+'-r93.zip')
    with zipfile.ZipFile(output,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for p in sorted(stage.iterdir()):
            info=zipfile.ZipInfo(p.name);info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=(stat.S_IFREG|(0o755 if p.name=='llama-server' else 0o644))<<16
            with p.open('rb') as src,archive.open(info,'w',force_zip64=True) as dst:shutil.copyfileobj(src,dst,1024**2)
    Path(str(output)+'.sha256').write_text(sha(output)+'  '+output.name+'\n',encoding='utf-8')
    return output
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('--work',type=Path,required=True)
    args=parser.parse_args();print(finalize(args.source,args.work))
