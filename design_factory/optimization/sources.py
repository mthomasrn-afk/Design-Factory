"""Exact source adapters over previously admitted verification boundaries."""
import csv
from fractions import Fraction
import json
from ..contracts import bounded, require, shape
from ..units import source, angled_presentation as angled, profile_presentation as profile
from .model import DEMANDS, digest, expand, make_demand, name, rows, tick

def contract(v):
    require(type(v) is int and v in (2,3,5,7,9),'OPTIMIZATION_CAD_VERSION')
    if v in (2,3,5):
        return {'concept':'concept.json','cad-manifest':'cad-result.json',**source.ROLES[v]},source.CAPS[v]
    obj=angled if v==7 else profile
    return {'concept':'concept.json','cad-manifest':'cad-result.json',**obj.ROLES},obj.CAPS

def _verified(v, staged, identity, ca, ma):
    if v==9:
        concept,_,_,_,tables,_=profile.validate_source(staged,identity,ca,ma)
        return concept,tables['cutlist']
    if v==7:
        check=angled.validate_source(staged,identity,ca,ma)
        return None,check.tables['cutlist']
    check=source.verify(v,staged,identity,ca,ma)
    table=csv.reader(bounded(staged['cutlist'],source.CAPS[v]['cutlist']).decode().splitlines(),strict=True)
    return check['concept'],(next(table),list(table))

def convert_cad(assemblies, supplied, approvals):
    demands=[]; excluded=[]; used=set(); seen=set()
    for a in assemblies:
        shape(a,('id','version','concept_sha256','manifest_sha256','material_map','default','overrides','exclusions'))
        key=name(a['id']); v=a['version']
        require(key not in seen and key in supplied,'OPTIMIZATION_SOURCE_ROSTER');seen.add(key)
        contract(v)
        ca,ma=digest(a['concept_sha256']),digest(a['manifest_sha256'])
        require((ca,ma) in approvals and (ca,ma) not in used,'OPTIMIZATION_CAD_APPROVAL')
        used.add((ca,ma))
        staged, ids=supplied[key]
        concept, (header, values)=_verified(v,staged,ids,ca,ma)
        require(len(demands)+len(excluded)+len(values)<=DEMANDS,'OPTIMIZATION_LIMIT')
        material_map=a['material_map']
        require(type(material_map) is dict and 1<=len(material_map)<=32,'OPTIMIZATION_SOURCE_MATERIAL')
        for k,m in material_map.items():
            name(k);name(m)
        default=a['default'];overrides=a['overrides']
        if default is not None:
            shape(default,('mode','rotate','allowance'))
        require(type(overrides) is dict and len(overrides)<=DEMANDS)
        exclusions={}
        for r in rows(a['exclusions'],DEMANDS):
            shape(r,('id','reason'))
            require(type(r['id']) is str and r['id'] not in exclusions and r['reason']=='unsupported-cylinder',
                    'OPTIMIZATION_EXCLUSION_ROSTER')
            exclusions[r['id']]=r['reason']
        items={p['part_id']:p for p in concept['parts']} if v in (2,3,9) else {}
        consumed=set(); pins=set(); touched=set(); rowids=set()
        for i, cells in enumerate(values):
            r=dict(zip(header,cells,strict=True))
            pid=name(r['component_id' if v==5 else 'part_id'])
            identifier=expand(ca+':'+pid,1)
            require(identifier not in rowids,'OPTIMIZATION_DUPLICATE_DEMAND')
            rowids.add(identifier)
            common={'authority':'cad','task_version':v,'concept_sha256':ca,'manifest_sha256':ma,
                    'cutlist_sha256':ids['cutlist'][0],'row_id':pid,'row_index':i,'occurrence':1}
            m=r['material_id'] if v!=9 else items[pid]['material']
            if v==5 and r['component_kind']=='pin':
                require(identifier in exclusions,'OPTIMIZATION_UNSUPPORTED_CYLINDER');pins.add(identifier)
                excluded.append({'id':identifier,'reason':exclusions[identifier],'source':common,'material':m,
                                 'length_ticks':tick(r['length_mm']+' mm'),
                                 'diameter_ticks':tick(r['diameter_mm']+' mm')})
                continue
            if v==9:
                cols=('length_um','width_um','thickness_um')
                raw=tuple(tick(Fraction(int(r[k]))) for k in cols)
                grain=r['grain_axis']
                pointer=f"/concept/parts/{next(j for j,p in enumerate(concept['parts']) if p['part_id']==pid)}/material"
            elif v==7:
                cols=tuple('raw_'+k+'_um' for k in ('length','width','thickness'))
                exact=[json.loads(r[k]) for k in cols]
                require(all(set(q)=={'numerator','denominator'} for q in exact),'OPTIMIZATION_GRID')
                raw=tuple(tick(Fraction(q['numerator'],q['denominator'])) for q in exact)
                # Polygon frame members use local l. Other admitted angled
                # stock has source-proved grain along its local first axis.
                require(r['grain_axis'] in ('l','x','y','z'),'OPTIMIZATION_SOURCE_GRAIN')
                grain='length';pointer=f'/cutlist/{i}/material_id'
            else:
                cols=tuple(('stock_' if v in (2,3) else '')+k+'_mm' for k in ('length','width','thickness'))
                raw=tuple(tick(r[k]+' mm') for k in cols)
                perm=items[pid]['axis_permutation'] if v in (2,3) else r['axis_permutation'].split(',')
                require(r['grain_axis']==perm[0],'OPTIMIZATION_SOURCE_GRAIN')
                if v==3:
                    require(raw==tuple(tick(Fraction(items[pid][k.replace('_mm','_um')])) for k in cols),
                            'OPTIMIZATION_SOURCE_DIMENSIONS')
                if v==5:
                    require(r['component_kind']=='board','OPTIMIZATION_SOURCE_SHAPE')
                grain='length';pointer=f'/cutlist/{i}/material_id'
            require(m in material_map,'OPTIMIZATION_SOURCE_MATERIAL');touched.add(m)
            assignment=overrides.get(identifier,default)
            shape(assignment,('mode','rotate','allowance'),'OPTIMIZATION_ASSIGNMENT_COVERAGE')
            if identifier in overrides:
                consumed.add(identifier)
            demands.append(make_demand(identifier,raw,{**assignment,'material':material_map[m],'grain':grain},
                 {**common,'material_pointer':pointer,'source_material':m,
                  'grain_pointer':f'/cutlist/{i}/grain_axis','dimensions':[f'/cutlist/{i}/{k}' for k in cols]}))
        require(consumed==set(overrides) and pins==set(exclusions) and touched==set(material_map),
                'OPTIMIZATION_ASSIGNMENT_COVERAGE')
    require(seen==set(supplied) and used==approvals,'OPTIMIZATION_SOURCE_ROSTER')
    return demands,excluded
