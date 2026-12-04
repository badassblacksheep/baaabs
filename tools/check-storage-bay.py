"""Measure the through compartment and rail penetrations on the exported donor."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from field10 import INCH
from survey_fit import ROOT, donor_datums


def crossings(triangles, point, axis):
    """Intersect an axis-parallel line with mesh triangles at a fixed transverse point."""
    uv = triangles[:, :, [i for i in range(3) if i != axis]]
    ab, ac = (uv[:, k]-uv[:, 0] for k in (1,2))
    det = ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
    valid = abs(det)>1e-12
    ab, ac, p = ab[valid], ac[valid], point-uv[valid, 0]
    b = (p[:,0]*ac[:,1]-p[:,1]*ac[:,0])/det[valid]
    c = (ab[:,0]*p[:,1]-ab[:,1]*p[:,0])/det[valid]
    hits = (b >= -1e-6) & (c >= -1e-6) & (b+c <= 1+1e-6)
    coords = triangles[valid, :, axis]
    x = coords[:,0]+b*(coords[:,1]-coords[:,0])+c*(coords[:,2]-coords[:,0])
    return np.unique(x[hits].round(6))


def verify(model):
    doc = model.doc
    design = json.loads((ROOT/'site/survey-results/underbody.json').read_text())['bay']
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    parts = {}
    rails = []
    for i in donor['children']:
        n = doc['nodes'][i]
        role = n.get('extras',{}).get('underbody_role','')
        if not (role.startswith('bay_') or (role=='chassis_rail' and n['extras']['end']=='front')):
            continue
        assert n['extras']['road_retained'] and not any(k in n for k in ('matrix','translation','scale','rotation'))
        prim, = doc['meshes'][n['mesh']]['primitives']
        pts = read_accessor(model,prim['attributes']['POSITION'])
        triangles = pts[read_accessor(model,prim['indices']).reshape(-1,3)].astype(float)
        if role == 'chassis_rail':
            rails.append(triangles.reshape(-1,3))
        else:
            assert doc['materials'][prim['material']]['name'].startswith('Workshop_bus_Bay_')
            parts.setdefault(role,[]).append(triangles)
    pan, = parts['bay_pan']
    bulkheads, frames = parts['bay_bulkhead'], parts['bay_openings']
    assert len(rails) == len(bulkheads) == len(frames) == 2
    assert len(parts['bay_ceiling']) == 3
    close = lambda a,b: np.testing.assert_allclose(a,b,atol=2e-6,rtol=0)
    lo, hi = pan.min(axis=(0,1)), pan.max(axis=(0,1))
    xmin, xmax, floor = lo[0], hi[0], hi[1]
    half, center = hi[2], (xmin+xmax)/2
    close([xmax-xmin, 2*half, center-donor_datums(doc)[0]], INCH*np.array(
        [design['insideLengthIn'],design['insideWidthIn'],design['centerFromFrontBumperIn']]))
    assert hi[1]-lo[1] > .004
    crest = pan.reshape(-1,3)
    crest = crest[np.isclose(crest[:,1],floor,rtol=0,atol=1e-6)]
    for side in (-1,1):
        assert len(np.unique(crest[np.isclose(crest[:,2],side*half),0])) > design['insideLengthIn']/design['corrugationPitchIn']
    ceiling = min(t[:,:,1].min() for t in parts['bay_ceiling'])
    close(ceiling-floor,design['insideHeightIn']*INCH)
    for points in rails:
        rail_low, rail_high = points.min(0), points.max(0)
        close(rail_low[1]-floor,design['underRailClearanceIn']*INCH)
        for wall in bulkheads:
            assert rail_low[0] < wall[:,:,0].min() < wall[:,:,0].max() < rail_high[0]
            # Every end-wall triangle physically clears the entire rail envelope.
            wmin, wmax = wall.min(axis=1), wall.max(axis=1)
            assert np.all((wmax[:,1]<rail_low[1]) | (wmin[:,1]>rail_high[1]) |
                          (wmax[:,2]<rail_low[2]) | (wmin[:,2]>rail_high[2]))
    shell = np.concatenate([t for group in parts.values() for t in group])
    rail_bottom = min(r[:,1].min() for r in rails)
    corridor_y = (floor+rail_bottom)/2
    # A line from each side door to its opposite traverses clear storage space.
    for x in (xmin+(xmax-xmin)/4, xmax-(xmax-xmin)/4):
        assert not len(crossings(shell,[x,corridor_y],2))
    center_hits = crossings(shell,[center,corridor_y],2)
    assert len(center_hits) == 4 and all(abs(center_hits) >= half-2e-6)
    # One continuous tray serves both openings; only the two end walls enclose it.
    end_hits = crossings(shell,[corridor_y,.05],0)
    assert len(end_hits) == 4
    close(end_hits[[1,2]],[xmin,xmax])
    metadata = doc['scenes'][doc.get('scene',0)]['extras']['storage_bay']
    close(metadata['target_m'],[center,(floor+ceiling)/2,0.])
    close(metadata['bay_x_m'],[xmin,xmax])
    close([metadata['floor_crest_m'],metadata['ceiling_m']],[floor,ceiling])
    print('Verified four open doorways, a continuous corrugated 91 × 92.5-inch pan, '
          'both rail penetrations and 11 inches clear under the rails.')


if __name__=='__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
