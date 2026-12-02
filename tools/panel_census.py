"""Balance the installed sheet count, keeping cuts and joins on mirrored facets."""
import copy
from itertools import combinations

import numpy as np

from paired_sheet_splits import matched_pairs, split_to_target
from panel_patterns import flat, joined_perimeter, set_contour, validate_outline


def joined(a, b, stock_fit):
    if (a['region']=='Hoof')!=(b['region']=='Hoof') or len(a['holes_m'])+len(b['holes_m'])>1:
        return None
    try:
        loop = joined_perimeter(a['vertices_m'], b['vertices_m'])
    except ValueError:
        return None
    if max(abs((loop-a['origin_m'])@a['normal']))>1e-6:
        return None
    # Remove collinear points where the retired seam ended on a straight edge.
    keep = []
    for prev,point,nxt in zip(np.roll(loop,1,axis=0),loop,np.roll(loop,-1,axis=0)):
        chord = nxt-prev
        if np.linalg.norm(chord)<1e-7:
            return None
        if np.linalg.norm(np.cross(point-prev,chord))>1e-7*np.linalg.norm(chord):
            keep.append(point)
    if len(keep)<3:
        return None
    uv = flat(a,np.asarray(keep))
    try:
        validate_outline(uv,a['id'])
        stock_fit(uv)
    except ValueError:
        return None
    result = copy.deepcopy(a)
    result['holes_m'] = a['holes_m']+b['holes_m']
    set_contour(result,keep)
    if abs(result['net_area_m2']-a['net_area_m2']-b['net_area_m2'])>2e-6:
        return None
    result['source_faces'] = a['source_faces']+b['source_faces']
    result['vertex_average_m'] = np.mean(keep,axis=0).tolist()
    result['merged_from_ids'] = [*a.get('merged_from_ids',[]),b['id'],*b.get('merged_from_ids',[])]
    return result


def balance(parts, previous, original, omitted, target, reserved, stock_fit):
    count = len(parts)-len(omitted)
    if (count-target)%2:
        raise ValueError('A paired edit requires an even difference in sheet count')
    before = {k:p['vertices_m'] for k,p in parts.items()}
    cuts, joins = [], []
    if count < target:
        cuts = split_to_target(parts,previous,original,omitted,target,reserved,stock_fit)
    while count > target:
        pairs = matched_pairs(parts,omitted,include_hooves=True)
        pairs.sort(key=lambda pair:(sum(parts[k]['net_area_m2'] for k in pair),pair))
        for first,second in combinations(pairs,2):
            group = [joined(parts[a],parts[b],stock_fit) for a,b in zip(first,second)]
            if not all(group):
                continue
            for a,b,panel in zip(first,second,group):
                parts[a] = panel
                del parts[b]
            joins.append(dict(kept=list(first),retired=list(second)))
            count -= 2
            break
        else:
            raise ValueError('No further mirrored coplanar convex join fits the stock')
    changed = {p for cut in cuts for p in cut['parents']}
    for join in joins:
        changed.update(join['kept']+join['retired'])
    return dict(cuts=cuts,joins=joins,parents={k:before[k] for k in sorted(changed) if k in before})
