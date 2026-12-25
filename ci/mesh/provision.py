# SPDX-License-Identifier: MIT
"""Verify staged exact admitted wheels and install into an isolated x64 CPython 3.11 environment.
Explicit public-content witness mode reconstructs exact reviewed constituent, never publishes it."""
import argparse,json,hashlib,pathlib,platform,tempfile,subprocess,urllib.request,os,sys,zipfile
HERE=pathlib.Path(__file__).resolve().parent
TOP=HERE.parents[1]
ADMISSION=TOP/'docs/DF-MESH-01-R1_A02_Distribution_Admission.md'
ADMISSION_SHA='39c45fcf3266257d0ba96cf4bfb09f0fcbe2dcc4a11c0b4ccc972edc2b710668'
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def admitted(system):
    raw=ADMISSION.read_bytes().replace(b'\r\n',b'\n')
    require(sha(raw)==ADMISSION_SHA,'admission digest mismatch')
    rows={}
    for line in raw.decode().splitlines():
        if not line.startswith('|'): continue
        cells=[x.strip() for x in line.strip('|').split('|')]
        if len(cells)==6 and cells[1]==system and cells[3].isdigit():
            rows[cells[2].strip(chr(96))]={'bytes':int(cells[3]),'sha256':cells[4].strip(chr(96))}
    require(len(rows)==5,'admitted row count')
    return rows
def verify(path,row):
    require(path.is_file() and not path.is_symlink(),'missing or linked wheel')
    require(path.stat().st_size==row['bytes'] and sha(path.read_bytes())==row['sha256'],'wheel identity mismatch')
    with zipfile.ZipFile(path) as z: require(z.testzip() is None,'wheel CRC')
def stage_witness(dest,rows):
    require(os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ARCH')=='X64','public runner witness only')
    pref='win_amd64' if platform.system()=='Windows' else 'manylinux'
    selected=[p for p in json.loads((HERE/'pins.json').read_text()) if pref in p['filename'] or p['filename'].startswith('trimesh-')]
    require(len(selected)==5,'publisher pin count')
    for p in selected:
        with urllib.request.urlopen(p['upstream_url'],timeout=90) as resp: b=resp.read()
        require(len(b)==p['bytes'] and sha(b)==p['sha256'],'publisher identity mismatch')
        f=dest/p['filename']; f.write_bytes(b)
        if f.name.startswith('trimesh-'):
            code=(HERE/'resource_projection.py').read_bytes().replace(b'\r\n',b'\n')
            require(sha(code)=='ae9761e3fda68318a743aacac363179ff7eaca89e1fd941f70a0b1e63e1cd914','projection identity mismatch')
            old=b'i.compress_type=zipfile.ZIP_DEFLATED;i.external_attr'
            require(code.count(old)==1,'projection correction scope')
            mod={'__name__':'projection'}
            exec(compile(code.replace(old,b'i.create_system=3;i.compress_type=zipfile.ZIP_DEFLATED;i.external_attr'),'<existing-pinned-projection>','exec'),mod)
            target=dest/'trimesh-5.2.6-1dfmeshreview-py3-none-any.whl';mod['build'](f,target);f.unlink()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    g=parser.add_mutually_exclusive_group(required=True)
    g.add_argument('--wheel-dir',type=pathlib.Path)
    g.add_argument('--public-content-witness',action='store_true')
    parser.add_argument('--venv',required=True,type=pathlib.Path)
    parser.add_argument('--receipt',required=True,type=pathlib.Path)
    a=parser.parse_args()
    require(sys.version_info[:2]==(3,11) and platform.machine().lower() in ('x86_64','amd64'),'CPython 3.11 x64 required')
    system=platform.system();require(system in ('Linux','Windows'),'unsupported platform')
    rows=admitted(system); require(not a.venv.exists() and not a.receipt.exists(),'existing output')
    with tempfile.TemporaryDirectory(prefix='df-mesh-wheels-') as t:
        wheel=pathlib.Path(t) if a.public_content_witness else a.wheel_dir
        if a.public_content_witness:stage_witness(wheel,rows)
        for n,row in rows.items():verify(wheel/n,row)
        # Synthetically tamper a scratch copy, check guard rejects before any installation.
        n=next(iter(rows)); bad=pathlib.Path(t)/'bad.whl';bad.write_bytes(b'wrong')
        try: verify(bad,rows[n])
        except RuntimeError: pass
        else: raise RuntimeError('hash mismatch guard failed')
        env=os.environ.copy();env.update(PIP_CONFIG_FILE=os.devnull,PIP_NO_INDEX='1',PIP_NO_CACHE_DIR='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PYTHONNOUSERSITE='1',HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9')
        subprocess.run([sys.executable,'-m','venv',str(a.venv)],check=True,env=env)
        python=a.venv/('Scripts/python.exe' if system=='Windows' else 'bin/python')
        subprocess.run([str(python),'-m','pip','install','--no-index','--no-deps',*[str(wheel/n) for n in rows]],check=True,env=env)
        check=subprocess.run([str(python),'-m','pip','check'],check=True,capture_output=True,text=True,env=env)
        inv=json.loads(subprocess.check_output([str(python),'-m','pip','list','--format=json'],env=env))
        expected={'trimesh':'5.2.6','numpy':'2.3.5','scipy':'1.16.3','python-fcl':'0.7.0.11','cython':'3.3.2'}
        installed={x['name'].lower():x['version'] for x in inv}
        require(all(installed.get(k)==v for k,v in expected.items()),'installed versions mismatch')
        receipt={'platform':system,'python':platform.python_version(),'runner_image':os.getenv('ImageVersion'),'packages':rows,'pin_mismatch_rejected':True,'pip_check':check.stdout.strip(),'inventory':inv,'route':'exact constituent public witness, private complete wrappers not transferred' if a.public_content_witness else 'caller staged authorized exact wheels; full notices required separately'}
        a.receipt.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return 0
if __name__=='__main__':sys.exit(main())
