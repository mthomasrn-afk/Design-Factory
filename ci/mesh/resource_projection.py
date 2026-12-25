# SPDX-License-Identifier: MIT
"""License-review-only archive transformation. No imports or functional tests of candidate package.
Creates a private review wheel only; not a release, not a qualified or approved distribution."""
import sys, pathlib,zipfile,hashlib,csv,io,base64,json
if not __debug__: raise RuntimeError("Optimization prohibited for review assertions")
PIN='157a7a72b69928e3664e308635e9ab70cd494fa49d6dbaab8882b6d1e65a7ae4'
REMOVE='trimesh/resources/schema/gltf2.schema.zip'
REMOVED_SHA='cbd1699297e47bbd439885c93b6807e57e3f830b3b2d706fc3a94488eb308ca8'
DIST='trimesh-5.2.6.dist-info/'
def hash_(b):return hashlib.sha256(b).hexdigest()
def build(src,dest):
 assert hash_(src.read_bytes())==PIN
 with zipfile.ZipFile(src) as z:
  assert z.testzip() is None
  old={i.filename:z.read(i) for i in z.infolist() if not i.is_dir()}
  assert len(old)==len(set(old)) and hash_(old[REMOVE])==REMOVED_SHA
  assert not (DIST+'DF-MESH-L03-RESOURCE-REVIEW.txt') in old
  data={n:b for n,b in old.items() if n not in (REMOVE,DIST+'RECORD')}
  if b'Build:' in data[DIST+'WHEEL']:raise ValueError('unexpected original build tag')
  # Tag distinguishes this resource-exclusion review from the publisher's original wheel.
  data[DIST+'WHEEL']=data[DIST+'WHEEL'].rstrip(b'\n')+b'\nBuild: 1dfmeshreview\n'
  doc=('PRIVATE RESOURCE EXCLUSION REVIEW. Not a qualified distribution or release.\n'
       'Original exact Trimesh 5.2.6 source/payload retained except restricted glTF schema resource. '
       'The schema-dependent validation capability is not supplied; runtime behavior and all other capability compatibility NOT TESTED. '
       'No changes to Python implementation or geometric functionality. Original source provenance and license obligations remain applicable.\n'
       'Original wheel sha256 '+PIN+'\nRemoved archive '+REMOVE+' sha256 '+REMOVED_SHA+'\n')
  data[DIST+'DF-MESH-L03-RESOURCE-REVIEW.txt']=doc.encode()
  f=io.StringIO(newline='');w=csv.writer(f,lineterminator='\n')
  for n,b in sorted(data.items()):w.writerow([n,'sha256='+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).rstrip(b'=').decode(),len(b)])
  w.writerow([DIST+'RECORD','','']);data[DIST+'RECORD']=f.getvalue().encode()
  with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as q:
   for n,b in sorted(data.items()):
    i=zipfile.ZipInfo(n,date_time=(2026,12,24,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED;i.external_attr=0o644<<16;q.writestr(i,b)
 with zipfile.ZipFile(dest) as q:
  assert q.testzip() is None and REMOVE not in q.namelist()
  for n,h,size in csv.reader(io.StringIO(q.read(DIST+'RECORD').decode())):
   if n==DIST+'RECORD':continue
   b=q.read(n);assert len(b)==int(size) and h=='sha256='+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).rstrip(b'=').decode()
  assert all(q.read(n)==b for n,b in old.items() if n not in (REMOVE,DIST+'RECORD',DIST+'WHEEL'))
  impl=[n for n in old if n.endswith('.py')]
  assert all(q.read(n)==old[n] for n in impl)
  return {'original':{'filename':src.name,'sha256':PIN,'bytes':src.stat().st_size},'private_review':{'filename':dest.name,'sha256':hash_(dest.read_bytes()),'bytes':dest.stat().st_size},'removed':{'path':REMOVE,'sha256':REMOVED_SHA,'bytes':len(old[REMOVE])},'changed_metadata':[DIST+'WHEEL',DIST+'RECORD',DIST+'DF-MESH-L03-RESOURCE-REVIEW.txt'],'unchanged_original_regular_payload_count':len(old)-3,'python_files_byte_identical':len(impl),'record_rows_verified':len(data)-1,'crc_pass':True,'removed_absent':True,'qualification':'STATIC_ARCHIVE_REVIEW_ONLY'}
if __name__=='__main__':
 print(json.dumps(build(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2])),indent=2))
