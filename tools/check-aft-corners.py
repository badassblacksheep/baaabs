"""Compare the two exported assemblies at the aft corners, head, stairs and retained wing seams."""
from collections import defaultdict
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, sheet_sources, transform_points
from survey_fit import INCH, ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
FOOT = 12*INCH
EPS = 2e-6


def geometry(model, before_apertures=False):
    by_name = defaultdict(list)
    doc = model.doc
    def visit(i, parent):
        node = doc['nodes'][i]
        matrix = parent @ node_matrix(node)
        mesh = node.get('mesh')
        if before_apertures:
            meta = node.get('extras', {})
            mesh = meta.get('aperture_source_mesh', meta.get('exterior_source_mesh', mesh))
        if mesh is not None:
            vertices = np.vstack([transform_points(read_accessor(model,p['attributes']['POSITION']),matrix)
                                  for p in doc['meshes'][mesh]['primitives']])
            by_name[node['name']].append(vertices)
        for child in node.get('children', []):
            visit(child,matrix)
    for root in doc['scenes'][doc['scene']]['nodes']:
        visit(root,np.eye(4))
    return by_name


def extent(vertices):
    return np.array([vertices.min(axis=0),vertices.max(axis=0)])


def close(a,b):
    np.testing.assert_allclose(a,b,atol=EPS,rtol=0)


def expect_same(a,b):
    assert len(a)==len(b)
    for old,new in zip(a,b,strict=True):
        close(old,new)


def sheets(model):
    return {k:transform_points(read_accessor(model,s['prim']['attributes']['POSITION']),s['world'])
            for k,s in sheet_sources(model).items()}


def convex_overlaps_rect(points,rect):
    """Strict positive overlap in plan by separating axes of a convex sheet and rectangle."""
    pts=np.unique(points[:,[0,2]],axis=0)
    center=pts.mean(axis=0)
    pts=pts[np.argsort(np.arctan2(pts[:,1]-center[1],pts[:,0]-center[0]))]
    edges=np.roll(pts,-1,axis=0)-pts
    for axis in [np.array([1,0]),np.array([0,1]),*np.column_stack((-edges[:,1],edges[:,0]))]:
        norm=np.linalg.norm(axis)
        if norm<EPS: continue
        p,r=pts@(axis/norm),rect@(axis/norm)
        if min(p.max(),r.max())-max(p.min(),r.min())<=EPS: return False
    return True


def check(old_model,new_model):
    old,new=map(geometry,(old_model,new_model))
    old_skin,skin=map(sheets,(old_model,new_model))
    sources=sheet_sources(new_model)
    assert len(old_skin)==len(skin)==206
    edited={'B-D-023','B-P-031','B-D-055','B-P-063','B-D-095','B-P-095','B-D-096','B-P-096'}
    assert old_skin.keys()-edited==skin.keys()-edited
    for pid in old_skin.keys()-edited:
        close(old_skin[pid],skin[pid])
    for name in old:
        if name.startswith(('Bus__','Left_tote_','Right_tote_','154028G','Proposed_transfer','Rear access gate')):
            expect_same(old[name],new[name])
    for pose in ('event','folded'):
        faces=[n for n in new if n.endswith(' | '+pose) and ' wing ' in n and ' · ' not in n]
        assert len(faces)==6
    core=np.vstack([v for name,group in new.items() if name.startswith('Plywood face ') for v in group])
    rear=core[:,0].max()
    floor=core[:,1].max()
    posts=[extent(v) for v in new['Guard post | event']]
    assert len({tuple(p.mean(axis=0).round(6)) for p in posts})==len(posts)
    for side,sign,parent,child in [('Driver',1,'B-D-023','B-D-096'),('Passenger',-1,'B-P-031','B-P-096')]:
        for pose in ('event','folded'):
            for leaf in (1,2):
                prefix=f'{side} wing {leaf}'
                for name in old:
                    if name.startswith(prefix) and name.endswith(' | '+pose):
                        expect_same(old[name],new[name])
            name=f'{side} wing 3 | {pose}'
            a,b=extent(old[name][0]),extent(new[name][0])
            close(a[0,0],b[0,0])
            close(a[:,1:],b[:,1:])
            close([a[1,0]-a[0,0],b[1,0]-b[0,0],b[1,0]-rear],[8*FOOT,12*FOOT,0])
        box=extent(new[f'{side} wing 3 | event'][0])
        radii=sorted(abs(box[:,2]))
        close([radii[1]-radii[0],box[1,1]], [2*FOOT,floor])
        corner_post,=[p for p in posts if np.allclose(p.mean(axis=0)[[0,2]],[rear,sign*radii[1]],atol=EPS)]
        # Both crown cuts are measured from the outer face of the post.
        face=max(sign*corner_post[:,2])
        close(skin[parent][:,0].min()-corner_post[1,0],INCH/8)
        close(min(sign*skin[child][:,2])-face,INCH/8)
        # All crown facets clear the additional walking rectangle, even when projected from above.
        rect=np.array([[x,sign*z] for x,z in [(rear-4*FOOT,radii[0]),(rear,radii[0]),
                                               (rear,radii[1]),(rear-4*FOOT,radii[1])]])
        for pid,v in skin.items():
            if 'Crown' in new_model.doc['nodes'][sources[pid]['node']]['name']:
                assert not convex_overlaps_rect(v,rect),pid
        # At the sloped sheet, the top of the clip lies in the facet plane, overlaps its
        # trimmed material, and the inner leg is flush to the outer face of the post.
        tab=new[f'{side} crown clip · sheet tab | event'][0]
        leg=new[f'{side} crown clip · post tab | event'][0]
        close(min(sign*leg[:,2]),face)
        assert leg[:,1].min()>corner_post[0,1] and leg[:,1].max()<corner_post[1,1]
        close(min(sign*tab[:,2]),face)
        assert max(sign*tab[:,2])>min(sign*skin[child][:,2])+INCH
        v=skin[child]
        normal=np.linalg.svd(v-v.mean(0),full_matrices=False)[2][-1]
        dist=(tab-v.mean(0))@normal
        close(min(abs(dist)),0)
        top=np.unique(tab[abs(dist)<EPS],axis=0)
        assert len(top)==4
        covered=top[sign*top[:,2] > min(sign*v[:,2])]
        assert len(covered)==2
        # Resolve both tip corners inside the finite convex sheet, not just its infinite plane.
        loop=np.unique(v[:,[0,2]],axis=0)
        c=loop.mean(0)
        loop=loop[np.argsort(np.arctan2(loop[:,1]-c[1],loop[:,0]-c[0]))]
        edges=np.roll(loop,-1,axis=0)-loop
        for pt in covered[:,[0,2]]:
            rel=pt-loop
            assert (edges[:,0]*rel[:,1]-edges[:,1]*rel[:,0]).min()>-EPS
    # Every head-side guard member in Rev 11 has an identical counterpart.
    threshold=min(old['Driver wing 3 | event'][0][:,0])
    for role in ('Guard post | event','Perimeter guard | event'):
        for vertices in old[role]:
            if vertices[:,0].max() < threshold+INCH:
                assert any(np.allclose(vertices,v,atol=EPS) for v in new[role])
    print('Verified six leaves in both poses, 8/8/12 ft per side, flush aft edges, two crown clips, ⅛ in reveals and preserved head/stair geometry.')


if __name__=='__main__':
    old_model,new_model=(Model(Path(p)) for p in sys.argv[1:])
    check(old_model,new_model)
