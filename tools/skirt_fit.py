"""Move the outer skirt knuckles, keeping shared edges and planar sheets together."""
import json
import numpy as np
from flat_panels import corners, junctions, plane
from paired_sheet_splits import MIRROR_FIT_M
from panel_patterns import area, points, value
from survey_fit import ROOT, INCH

SITE = ROOT / 'site'
RELEASE = json.loads((SITE / 'assets/vehicle-release.json').read_text())
DESIGN = json.loads((SITE / RELEASE['body']).read_text())


def widen(parts):
    xyz, ids, fixed = corners(parts)
    body = np.unique(np.concatenate([ids[k] for k,p in parts.items() if p['region']=='Body']))
    peaks = np.zeros(len(xyz), dtype=bool)
    peaks[body] = abs(xyz[body,1]) > DESIGN['peakRadiusThresholdM']
    active = set()
    for key, indices in ids.items():
        p = parts[key]
        if p['region'] != 'Body' or p['holes_m'] or p.get('dj_booth'):
            fixed.update(indices)
        elif peaks[indices].any() or 'skirt' in p['name'].lower() or 'flank' in p['name'].lower():
            active.update(indices)
        else:
            fixed.update(indices)
    junction_edges = junctions(xyz, ids)
    free = sorted(active - fixed)
    rows, targets = [], []
    def constrain(indices, coefficients, target=0.):
        row = np.zeros(len(xyz))
        row[indices] = coefficients
        if row[free].any() or target:
            rows.append(row[free])
            targets.append(target)

    for indices in ids.values():
        if len(indices) > 3 and active.intersection(indices):
            local = xyz[indices]
            axes = np.linalg.svd(local-local.mean(0), full_matrices=False)[2][:2]
            chart = np.column_stack((np.ones(len(local)), (local-local.mean(0)) @ axes.T))
            for weights in np.linalg.qr(chart, mode='complete')[0][:,3:].T:
                constrain(indices, weights)
    for i,a,b,t in junction_edges:
        constrain([i,a,b], [1., t-1., -t])
    # Match the lateral motion of mirror partners where the two skins share a seam plan.
    for i in free:
        if xyz[i,1] >= 0:
            continue
        gaps = np.linalg.norm(xyz - xyz[i] * [1,-1,1], axis=1)
        peer = int(np.argmin(gaps))
        if gaps[peer] <= MIRROR_FIT_M:
            constrain([i,peer], [1.,1.])
    for i in np.flatnonzero(peaks):
        constrain([i], [1.], np.sign(xyz[i,1]) * DESIGN['peakExtensionIn'] * INCH)
    matrix = np.array(rows)
    motion = np.linalg.lstsq(matrix, targets, rcond=1e-7)[0]
    if np.max(abs(matrix @ motion - targets)) > 1e-7:
        raise ValueError('Skirt peaks conflict with a fixed edge or panel plane')
    offsets = np.zeros(len(xyz))
    offsets[free] = motion
    fitted = xyz.copy()
    fitted[:, 1] += offsets
    # Adjacent sides of the aft seam were split at different heights. Weld the
    # two triangular returns to the opposing break, giving both chains the
    # same upper and lower edges without moving the wider skirt's knuckles.
    for seam in DESIGN['aftSkirtSeams']:
        opposing = set.intersection(*(set(ids[k]) for k in seam['opposingPair']))
        destination, = opposing
        split = set.intersection(*(set(ids[k]) for k in seam['splitPair']))
        source = min(split, key=lambda i: np.linalg.norm(fitted[i] - fitted[destination]))
        fitted[source] = fitted[destination]
    changed = set()
    for key, indices in ids.items():
        if np.max(abs(fitted[indices] - xyz[indices])) < 1e-8:
            continue
        p = parts[key]
        v = np.array(p['vertices_m']) + (fitted[indices] - xyz[indices])
        center, n = plane(v)
        if n @ p['normal'] < 0:
            n *= -1
        u = p['u_axis'] - n * (p['u_axis'] @ n)
        u /= np.linalg.norm(u)
        w = np.cross(n,u)
        if w @ p['v_axis'] < 0:
            w *= -1
        uv = (v-center) @ np.stack([u,w]).T
        error = np.max(abs((v-center) @ n))
        if error > 1e-6 or p['holes_m']:
            raise ValueError('Invalid skirt adjustment on '+key)
        p.update(vertices_m=points(v), vertex_average_m=points([center])[0], origin_m=center.tolist(),
                 normal=points([n])[0], u_axis=u.tolist(), v_axis=w.tolist(), flat_vertices_m=points(uv),
                 tilt_from_horizontal_deg=value(np.degrees(np.arccos(np.clip(abs(n[2]),0.,1.)))),
                 net_area_m2=value(area(uv)),planarity_error_mm=value(error*1000))
        changed.add(key)
    return changed
