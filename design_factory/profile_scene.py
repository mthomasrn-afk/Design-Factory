"""Profile-specific scene lineage projected onto qualified studio helpers."""
from .angled_scene_plan import box,placements
from .joinery_scene import grid
from .profile_documents import q

OP='blender.render-profile-woodworking-assembly'
TRACE_ROLES=('profile-parts','profile-mesh','profile-checks','native-cad','step')
TRACE=('concept_sha256','cad_manifest_sha256','cad_task_sha256',*(r.replace('-','_')+'_sha256' for r in TRACE_ROLES))
POLICY={'cad_authority':'FreeCAD','proxy':'certified-profile-chord-not-dimensional',
        'max_quantization_um':1,'max_transfer_um':5,'max_arc_sagitta_um':50}
SCENE_CHECKS=('profile-scene-lineage','profile-scene-exchange-certified',
              'profile-scene-native-reopen-rerender','profile-scene-transfer-and-scratch-verified',
              'profile-scene-inputs-and-artifacts-immutable')
def catalog_for(concept,plan,mesh,cert):
    parts={p['part_id']:p for p in mesh['parts']}; source={x['part_id']:x for x in concept['parts']}
    records={x['part_id']:x for x in plan['parts']}
    catalog={}
    for pid,p in sorted(source.items()):
        pos=p['position_um'];dims=[p['stock_'+k+'_um'] for k in ('length','width','thickness')]
        meta=parts[pid];r=records[pid];volume=cert['components'][pid]['mesh_volume_um3']
        catalog[pid]={'part_id':pid,'material_id':p['material'],'grain_axis':p['grain_axis'],
          'stock_bounds_um':pos+[a+b for a,b in zip(pos,dims)],'mesh_bounds_um':box(meta['vertices_um']),
          'pivot_um':[a+b//2 for a,b in zip(pos,dims)],'origin_um':[q((i,i)) for i in pos],
          'axes':[[q((int(i==j),int(i==j))) for j in range(3)] for i in range(3)],
          'stock_size_um':[q((i,i)) for i in dims],'feature_ids':[f'{pid}-loop-{i}' for i in range(len(r['loops']))],
          'cad_volume_um3':q(r['metrics']['volume_um3']),'mesh_volume_um3':f'{volume[0]}/{volume[1]}'}
    return catalog

def transport(concept,plan,mesh,trace,cert):
    catalog=catalog_for(concept,plan,mesh,cert)
    layout,moves=grid({pid:c['stock_bounds_um'] for pid,c in catalog.items()})
    return {'trace':trace,'layout':layout,'parts':list(catalog.values()),
            'mesh':{'parts':sorted(mesh['parts'],key=lambda p:p['part_id'])},
            'states':{x:placements(catalog,moves,x) for x in ('assembled','exploded')}}
