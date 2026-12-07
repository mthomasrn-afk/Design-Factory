"""Use the qualified portable scene studio for the profile scene route."""
import sys,json
from pathlib import Path
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from design_factory.blender_angled_build import build
from design_factory.profile_scene import OP,POLICY
if __name__=='__main__':
    if bpy.app.version_string!='4.5.17 LTS':
        print('UNSUPPORTED_NATIVE_VERSION: '+bpy.app.version_string,flush=True);raise SystemExit(64)
    output,data=map(Path,sys.argv[sys.argv.index('--')+1:])
    build(output,json.loads(data.read_bytes()),operation=OP,policy=POLICY)
