"""Apply one synthetic alteration to a detached native qualification file."""
from pathlib import Path
import sys
if '--' in sys.argv:
    import bpy
    src,dst,mode=sys.argv[sys.argv.index('--')+1:]
    assert Path(src).resolve()!=Path(dst).resolve() and not Path(dst).exists()
    assert bpy.ops.wm.open_mainfile(filepath=src,load_ui=False,use_scripts=False)=={'FINISHED'}
    p=next(x for x in bpy.context.scene.objects if x.name.startswith('part__'))
    if mode=='mesh':p.data.vertices[0].co.x+=.002
    elif mode=='translation':p.location.x+=.002
    elif mode=='material':p.data.materials[0].diffuse_color=(1,0,0,1)
    elif mode=='lineage':bpy.context.scene['joinery_lineage']='{}'
    elif mode=='camera':bpy.context.scene.camera.location.x+=.1
    else:raise ValueError(mode)
    assert bpy.ops.wm.save_as_mainfile(filepath=dst,relative_remap=False)=={'FINISHED'}
else:
    sys.path.insert(0,sys.argv[1])
    import FreeCAD as App,Part
    import sys
    from pathlib import Path
    src,dst,mode=sys.argv[2:]
    assert Path(src).resolve()!=Path(dst).resolve() and not Path(dst).exists()
    doc=App.openDocument(src)
    try:
        if mode=='constraint':doc.getObject('Loop000_0').delConstraint(0)
        elif mode=='placement':doc.getObject('Board000').Placement.Base.x+=10
        elif mode=='edge-order':
            # P07's unaltered rectangular boundary is rebuilt with rotated
            # native slots, so the solid is nominally identical, but source
            # edge i points to the wrong indexed sketch member.
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
            from design_factory.profile_build import sketch_geometry
            sk=doc.getObject('Loop000_0')
            points=[(100000,0),(100000,80000),(0,80000),(0,0)]
            loop=[{'kind':'line','start_um':a,'end_um':b} for a,b in zip(points,points[1:]+points[:1])]
            for i in reversed(range(sk.GeometryCount)):sk.delGeometry(i)
            sketch_geometry(sk,loop)
        elif mode=='stock':
            blank=doc.getObject('Blank000');blank.Width=blank.Width.Value+4
        elif mode=='lost-hole':
            c=doc.getObject('Opening000_1')
            c.Tool=doc.getObject('Extrude000_0')
        else:raise ValueError(mode)
        doc.recompute();doc.saveAs(dst)
    finally:App.closeDocument(doc.Name)
