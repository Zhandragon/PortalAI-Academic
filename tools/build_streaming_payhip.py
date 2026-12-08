"""Build unbundled Full kits against the byte-verified D/E/GitHub baseline.

Never edits the existing bundled installers or installed applications. Public
Academic release archives are the pinned shared-file source, not the installed
edition: the result must match every Full application member before publication.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

REPO=Path(__file__).resolve().parents[1]
SOURCE=REPO/'InstallerSources/Payhip'
sys.path.insert(0,str(REPO/'InstallerSources/Windows'))
sys.path.insert(0,str(SOURCE))
import prepare

VERSION='2026.12.06-Desktop-r95'
REVISION='2026.12.06-PayHip-online25'
BASE_PINS={}
SHARED_INPUTS=None
SHARED_VERSION=None
TARGET_EDITION="Full"
COMPILER=Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')

def pin(path,name=None):
 p=Path(path);return dict(path=name or p.name,bytes=p.stat().st_size,sha256=prepare.digest(p))

def data_pin(name,data,mode=0o644):
 return dict(path=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),mode=mode)

class Package:
 def __init__(self,path,system):
  self.path=path;self.system=system
  self.archive=zipfile.ZipFile(path) if system=='Windows' else tarfile.open(path,'r:gz')
  self.root='' if system=='Windows' else path.name.removesuffix('.tar.gz')+'/'
  self.members={i.filename:i for i in self.archive.infolist()} if system=='Windows' else {i.name[len(self.root):]:i for i in self.archive.getmembers() if i.isfile()}
 def read(self,name):
  if self.system=='Windows':return self.archive.read(name)
  with self.archive.extractfile(self.members[name]) as f:return f.read()
 def mode(self,name):return 0o644 if self.system=='Windows' else self.members[name].mode&0o777
 def close(self):self.archive.close()

def make_spec(system,inputs,work,native_exe):
 version,academic_sha,full_sha=BASE_PINS[system]
 suffix='.zip' if system=='Windows' else '.tar.gz'
 packs={}
 for edition,expected in [('Academic',academic_sha),('Full',full_sha)]:
  source_inputs=SHARED_INPUTS if edition=='Academic' and SHARED_INPUTS else inputs
  source_version=SHARED_VERSION if edition=='Academic' and SHARED_VERSION else version
  source_edition='Academic' if edition=='Academic' else TARGET_EDITION
  p=source_inputs/f'PortalAI-{source_edition}-{system}-Installer-{source_version}{"" if system=="Windows" else "-suite"}{suffix}'
  if prepare.digest(p)!=expected:raise ValueError('Baseline drift: '+p.name)
  packs[edition]=Package(p,system)
 base,full=packs['Academic'],packs['Full']
 payload='payload.zip' if system=='Windows' else 'payload.tar.gz'
 try:
  base_outer=[data_pin(n,base.read(n),base.mode(n)) for n in base.members]
  for edition,p in packs.items():(work/f'{system}-{edition}-payload{suffix}').write_bytes(p.read(payload))
  paths={e:work/f'{system}-{e}-payload{suffix}' for e in packs}
  inventories={e:prepare.payload_inventory(p,system) for e,p in paths.items()}
  base_rows={r['path']:r for r in inventories['Academic']};full_rows={r['path']:r for r in inventories['Full']}
  changed=[n for n,r in full_rows.items() if base_rows.get(n)!=r]
  removed=sorted(set(base_rows)-set(full_rows))
  # Edition changes must remain source/configuration; never smuggle a native
  # dependency back into the store archive through an edition overlay.
  forbidden=('.dll','.exe','.pyd','.so','.dylib','.zip','.gz','.7z','.whl','.onnx')
  if any(n.lower().endswith(forbidden) or full_rows[n]['type']!='file' for n in changed):
   raise ValueError('Non-source edition difference needs review')
  overlay_path=work/f'{system}-Full-edition.zip';payload_overlay=[];outer_overlay=[]
  with zipfile.ZipFile(overlay_path,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as out:
   for n in full.members:
    if n==payload:continue
    data=native_exe.read_bytes() if system=='Windows' and n=='PortalAI-Install.exe' else full.read(n)
    if n in base.members and data==base.read(n):continue
    row=data_pin(n,data,full.mode(n));outer_overlay.append(row);out.writestr('outer/'+n,data)
   if system=='Windows':
    with zipfile.ZipFile(paths['Full']) as contents:
     for n in changed:
      data=contents.read(n);row=data_pin(n,data);payload_overlay.append(row);out.writestr('payload/'+n,data)
   else:
    with tarfile.open(paths['Full'],'r:gz') as contents:
     for entry in contents:
      if entry.name not in changed:continue
      data=contents.extractfile(entry).read();row=data_pin(entry.name,data,entry.mode&0o777);payload_overlay.append(row);out.writestr('payload/'+entry.name,data)
  overlay=pin(overlay_path);overlay['file']='editions/'+overlay.pop('path')
  base_pin=pin(base.path);base_pin['file']=base_pin.pop('path');base_pin['url']=f'https://github.com/Zhandragon/PortalAI-Academic/releases/download/v{SHARED_VERSION or version}/'+base.path.name
  base_pin['root']=base.root.rstrip('/')
  source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip()
  result=dict(source_commit=source_commit,platform=system,application_version=version,packaging_revision=REVISION,base=base_pin,base_outer=base_outer,
    overlay=overlay,outer_overlay=outer_overlay,outer_remove=sorted(set(base.members)-set(full.members)),
    payload_overlay=payload_overlay,payload_remove=removed,full_payload_inventory=inventories['Full'],
    full_baseline_sha256=full_sha,edition=TARGET_EDITION,output_folder=f'PortalAI-{TARGET_EDITION}-{system}-{version}',preparation_reserve_bytes=8*1024**3)
  print(system+': '+str(len(changed))+' edition source files; '+str(len(full_rows))+' target payload members',flush=True)
  return result,overlay_path
 finally:
  for p in packs.values():p.close()

def native_pins(specs):
 lines=['case "$SYSTEM/$ARCH" in']
 for system in ('Mac','Linux'):
  if system not in specs:continue
  spec=specs[system];base=spec['base'];outer={r['path']:r for r in spec['base_outer']}
  for arch in (('arm64','x86_64') if system=='Mac' else ('x86_64',)):
   runtime=f'python-runtime-{arch}.tar.gz' if system=='Mac' else 'python-runtime.tar.gz'
   lines.append(f'  {system}/{arch})')
   for key,value in [('BASE_FILE',base['file']),('BASE_ROOT',base['root']),('BASE_URL',base['url']),('BASE_SHA',base['sha256']),('BASE_BYTES',base['bytes']),('RUNTIME_FILE',runtime),('RUNTIME_SHA',outer[runtime]['sha256'])]:
    if "'" in str(value):raise ValueError('Unexpected shell pin')
    lines.append(f"    {key}='{value}'")
   lines.append('    ;;')
 lines.extend(["  *) echo 'This platform is not included in the kit.' >&2; exit 2;;",'esac'])
 return '\n'.join(lines)

def compile_bootstrap(folder,platform,work):
 code=(SOURCE/'Bootstrap.cs').read_text(encoding='utf-8').replace('__KIT_MANIFEST_SHA__',prepare.digest(folder/'KIT-SHA256.json')).replace('__PLATFORM__',platform)
 source=work/f'Bootstrap-{folder.name}.cs';source.write_text(code,encoding='utf-8')
 name='Prepare All Three Systems.exe' if platform=='all' else 'Install PortalAI.exe'
 subprocess.run([str(COMPILER),'/nologo','/target:exe','/platform:x64','/out:'+str(folder/name),'/reference:System.IO.Compression.dll','/reference:System.IO.Compression.FileSystem.dll','/reference:System.Web.Extensions.dll',str(source)],check=True)

def kit_readme(profile):
 return f'''PORTALAI FULL — {profile.upper()} — PAYHIP ONLINE INSTALLER
One Full/uncensored offering. Standard and abliterated model options.

Windows, Mac and Linux applications: 2026.12.06-Desktop-r95.
Packaging: {REVISION}. Platform features differ; this is not a claim of new
Mac/Linux feature parity or physical Mac/Linux acceptance.

GET STARTED
Extract this entire ZIP to a writable folder. Keep all files together.
Windows: open Install PortalAI.exe (or Prepare All Three Systems.exe).
Mac: open Install PortalAI.command (or Prepare All Three Systems.command).
If your ZIP extractor does not preserve executable permissions, run
bash "Install PortalAI.command" in Terminal from the extracted folder.
Linux: run sh Install-PortalAI.sh (or sh Prepare-All-Three-Systems.sh).
The universal kit prepares native installers for all three systems on one drive.
Run each prepared installer on its matching OS. It does not install another OS.
An existing prepared folder is preserved; use a new extracted kit for a new run.

WHAT DOWNLOADS SEPARATELY
The application dependency payload comes from the existing public Academic
GitHub release. Setup verifies that archive, applies the included Full edition
source/configuration, and checks EVERY resulting application member against the
bundled Full release. The resulting application is Full, not Academic.
No private GitHub membership or account token is required for core setup.
Independent expert streaming and synchronized memory settings are included in
the application. The native runtime, Qwen MoE and GLM weights are optional
separate downloads. Streaming v2 installs beside the old engine, disabled by
default, with independent cache/prefetch/prefill/CPU-sharing/MTP controls and
disable/uninstall/rollback support. Hardware inference and speed tests remain
pending. GLM is experimental and never selected automatically.
Qwen4 35B-A3B Q4_K_M and its Full abliterated partner are optional in r93.
The pair and matching vision projectors require about 65.6 GiB, plus runtime.
Capacity recommendations target 24 GiB dedicated VRAM: RTX 3090 + 32 GiB RAM
uses up to 8,192 context; RTX 4090 + 64 GiB RAM uses up to 16,384 context.
Fresh free-memory checks still gate loading. Qwen4 has its own compatible
engine and uses the shared Settings/Chat effort and experimental streaming
controls. These are capacity recommendations, not measured speed claims.
Full offers separate standard GLM IQ2_XXS (94.85 GiB) and merged Lucid
abliterated Q2_K_XL (101.25 GiB) options. Academic retains one standard GLM
entry. Both choices are manual-only and memory-gated; explicit standard choices
do not fall back to abliterated weights. Published Q8 results do not prove Q2 quality.
Initial shared downloads are about 633 MiB Windows, 563 MiB Mac and 509 MiB Linux;
the universal kit retrieves all three. Large selected models download later and
can require tens or hundreds of GB. Reserve at least 8 GiB to prepare one kit,
plus the installation/model space reported by the native installer.
Windows may fetch an 11 MiB official Python bootstrap. The Windows UI carries
its small PSF-licensed Python bootstrap; large application dependencies,
including GPL/LGPL tools, are not prebundled in this Payhip download.

COMPATIBILITY
Windows x64; Linux x86-64; Apple silicon or Intel Mac using the matching runtime.
Use a writable filesystem with native execution support. Stock macOS normally
cannot write NTFS drives. Native streaming packages download separately for each OS and architecture.
Host GPU drivers and compatible hardware remain required. RAM, VRAM, acceleration and workflow support vary by model and OS.
Mac and Linux support is experimental; no new native end-to-end validation.
Optional companion utilities retain their own download/access requirements.
Unsigned independent software may display normal operating-system prompts.

LICENCES AND SOURCE
PortalAI retains its included GPLv3 licence. Downloaded components retain their
own licences and source notices; moving a download does not relicense them.
Models are optional, suggested/supported examples. Downloads are unchecked by
default and require license/source review. Some weights are noncommercial or
have other restrictions; purchasing the harness does not license those weights.
Custom chat model downloads support validated single-file dense Qwen3 GGUF,
with a publisher license URL, direct HTTPS file URL, SHA-256 and exact byte size.
Existing installed models are preserved; no new weight is sold in this kit.
Edition source overlays are readable ZIPs in editions/. Shared application
source and notices are in the public Academic repository at the corresponding
release tag. Matching loader/Windows installer build source is supplied in the
separate source ZIP. Full model policies are preserved by the verified overlay.

HELP
genesislung@gmail.com. See https://payhip.com/Zhandragon/portalai for setup information and
https://payhip.com/b/Kw54p for the purchase and compatibility refund details.
'''

def build(inputs,output,bootstrap):
 for system in ('Windows','Mac','Linux'):
  suffix='.zip' if system=='Windows' else '-suite.tar.gz'
  pins=[]
  for edition in ('Academic','Full'):
   source_inputs=SHARED_INPUTS if edition=='Academic' and SHARED_INPUTS else inputs
   source_version=SHARED_VERSION if edition=='Academic' and SHARED_VERSION else VERSION
   source_edition='Academic' if edition=='Academic' else TARGET_EDITION
   p=source_inputs/f'PortalAI-{source_edition}-{system}-Installer-{source_version}{suffix}'
   expected=Path(str(p)+'.sha256').read_text(encoding='utf-8').split()[0]
   assert prepare.digest(p)==expected
   pins.append(expected)
  BASE_PINS[system]=(VERSION,*pins)
 if output.exists():raise FileExistsError(output)
 output.mkdir(parents=True)
 reports=[]
 with tempfile.TemporaryDirectory(prefix='portalai-payhip-build-') as temp:
  work=Path(temp)
  spec=importlib.util.spec_from_file_location('native_builder',REPO/'InstallerSources/Windows/build.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
  native_exe=work/'PortalAI-Install.exe';builder.build(bootstrap,native_exe)
  specs={};overlays={}
  for system in BASE_PINS:specs[system],overlays[system]=make_spec(system,inputs,work,native_exe)
  for profile in ('Windows','Mac','Linux','Universal'):
   folder=output/f'PortalAI-Full-{profile}-PayHip-{REVISION}';folder.mkdir();(folder/'editions').mkdir()
   selected=dict(specs) if profile=='Universal' else {profile:specs[profile]}
   for system in selected:shutil.copy2(overlays[system],folder/'editions'/overlays[system].name)
   for name in ('prepare.py','json_patch.py'):shutil.copy2(SOURCE/name,folder/name)
   for name in ('installer_core.py','installer_storage.py'):shutil.copy2(REPO/'InstallerSources/Windows'/name,folder/name)
   shutil.copy2(REPO/'LICENSE',folder/'LICENSE-PortalAI.txt')
   if 'Windows' in selected:
    with zipfile.ZipFile(bootstrap) as z:(folder/'LICENSE-Python.txt').write_bytes(z.read('LICENSE.txt'))
   prepare.write_json(folder/'payhip-manifest.json',dict(schema=1,edition='Full',packaging_revision=REVISION,platforms=selected))
   (folder/'START_HERE.txt').write_text(kit_readme(profile),encoding='utf-8')
   if profile!='Windows':
    text=(SOURCE/'bootstrap.sh').read_text(encoding='utf-8').replace('__NATIVE_PINS__',native_pins(selected)).replace('__PLATFORM__','all' if profile=='Universal' else profile).replace('__MODE__','prepare' if profile=='Universal' else 'install')
    for name in (['Prepare All Three Systems.command','Prepare-All-Three-Systems.sh'] if profile=='Universal' else (['Install PortalAI.command'] if profile=='Mac' else ['Install-PortalAI.sh'])):
     (folder/name).write_text(text,encoding='utf-8',newline='\n');(folder/name).chmod(0o755)
   files=[p for p in sorted(folder.rglob('*')) if p.is_file()]
   prepare.write_json(folder/'KIT-SHA256.json',[pin(p,p.relative_to(folder).as_posix()) for p in files])
   (folder/'BOOTSTRAP-SHA256SUMS').write_text(''.join(prepare.digest(p)+'  '+p.relative_to(folder).as_posix()+'\n' for p in files)+prepare.digest(folder/'KIT-SHA256.json')+'  KIT-SHA256.json\n',encoding='utf-8',newline='\n')
   if 'Windows' in selected:compile_bootstrap(folder,'all' if profile=='Universal' else 'Windows',work)
   archive=output/(folder.name+'.zip')
   with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for p in sorted(folder.rglob('*')):
     if p.is_file():
      entry=zipfile.ZipInfo.from_file(p,p.relative_to(folder).as_posix())
      entry.create_system=3
      entry.external_attr=(0o100755 if p.suffix in ('.command','.sh') else 0o100644)<<16
      entry.compress_type=zipfile.ZIP_DEFLATED
      with p.open('rb') as reader,z.open(entry,'w') as writer:shutil.copyfileobj(reader,writer,4*1024**2)
   reports.append(dict(profile=profile,**pin(archive)))
  prepare.write_json(output/'build-report.json',dict(packaging_revision=REVISION,baseline=BASE_PINS,kits=reports,shared_runtime_source='Existing public Academic GitHub releases; Full application file parity is mandatory',native_installer_sha256=prepare.digest(native_exe),full_native_install_tested=False))
  print(json.dumps(reports),flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--inputs',type=Path,required=True)
 p.add_argument('--output',type=Path,required=True)
 p.add_argument('--bootstrap',type=Path,required=True)
 p.add_argument('--shared-inputs',type=Path,help='Already-published Academic dependency archives, with SHA-256 sidecars')
 p.add_argument('--shared-version',help='Exact immutable release version for shared archives')
 p.add_argument('--edition',choices=('Full','Academic'),default='Full')
 a=p.parse_args()
 if bool(a.shared_inputs)!=bool(a.shared_version):p.error('--shared-inputs and --shared-version must be supplied together')
 SHARED_INPUTS=a.shared_inputs.resolve() if a.shared_inputs else None
 SHARED_VERSION=a.shared_version;TARGET_EDITION=a.edition
 build(a.inputs.resolve(),a.output.resolve(),a.bootstrap.resolve())
