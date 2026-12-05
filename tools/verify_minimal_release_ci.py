"""Verify published online kits and reconstruct their declared application files.

This stages public files only; it never passes --install or launches a model.
Run with Python 3.11+. Private release downloads use gh's existing authentication.
"""
from pathlib import Path,PurePosixPath
import hashlib,json,os,shutil,subprocess,sys,urllib.request,zipfile
ROOT=Path(__file__).resolve().parents[1]
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    config=json.loads((ROOT/'tools/minimal-online-release.json').read_text())
    work=ROOT/'build/minimal-verification';work.mkdir(parents=True,exist_ok=True)
    results=[]
    for row in config['kits']:
        archive=work/row['file']
        if not archive.exists():
            if row['private']:
                subprocess.run(['gh','release','download',config['tag'],'--repo',row['repository'],'--pattern',row['file'],'--dir',str(work)],check=True)
            else:
                request=urllib.request.Request(row['url'],headers={'User-Agent':'PortalAI-Release-Check'})
                with urllib.request.urlopen(request,timeout=60) as source,archive.open('xb') as output:
                    count=0
                    while data:=source.read(1024**2):
                        count+=len(data)
                        if count>row['bytes']:raise ValueError('Archive exceeds pin')
                        output.write(data)
        assert archive.stat().st_size==row['bytes'] and sha(archive)==row['sha256']
        kit=work/archive.stem
        if not kit.exists():
            kit.mkdir();seen=set()
            with zipfile.ZipFile(archive) as z:
                for entry in z.infolist():
                    name=entry.filename;p=PurePosixPath(name)
                    if entry.is_dir():continue
                    assert name not in seen and not p.is_absolute() and '\\' not in name and ':' not in name and all(x not in ('','.','..') for x in name.split('/'))
                    assert (entry.external_attr>>16)&0o170000 in (0,0o100000)
                    seen.add(name);target=kit.joinpath(*p.parts);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(entry))
        manifest=json.loads((kit/'payhip-manifest.json').read_text());out=work/('prepared-'+archive.stem)
        for platform,spec in manifest['platforms'].items():
            record=out/(spec['output_folder']+'.verification.json')
            if not record.exists():
                subprocess.run([sys.executable,'-I','-B',str(kit/'prepare.py'),'--platform',platform,'--cache',str(work/'Downloads'),'--output',str(out)],check=True)
            report=json.loads(record.read_text());assert report['matches_declared_inventory'] and report['application_version']==config['application_version']
            results.append(dict(kit=row['file'],platform=platform,verified_members=report['verified_payload_members']))
        # Only this verifier's reconstructed public staging is retired. Shared
        # checked downloads remain reusable for the next kit and no app is run.
        assert out.resolve().is_relative_to(work.resolve()) and out.name.startswith('prepared-')
        shutil.rmtree(out)
    (work/'verification-results.json').write_text(json.dumps(results,indent=2)+'\n')
    print('Verified '+str(len(config['kits']))+' kits and '+str(len(results))+' native payload reconstructions.')
if __name__=='__main__':main()
