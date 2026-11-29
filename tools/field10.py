"""Measured donor dimensions. Lengths in the measurement record are inches."""
import json

from survey_fit import INCH, ROOT

CONFIG = json.loads((ROOT/'site/structural/field-10/design.json').read_text())
SURVEY = json.loads((ROOT/'site'/CONFIG['survey']).read_text())
READINGS = {m['id']: m for m in SURVEY['measurements']}


def reading(key):
    m = READINGS[key]
    return m['value'] if 'value' in m else sum(m['range'])/2


def seams():
    centers = [reading(f'ROOF-{i:03}') for i in range(2, 8)]
    for key in ['ROOF-009', 'ROOF-010']:
        centers.append(centers[-1] + reading(key))
    assert len(centers) == reading('ROOF-001')
    return centers


def rail(end):
    keys = ('CH-001','CH-002','CH-003') if end=='front' else ('CH-009','CH-010','CH-011')
    outside, inside, height = (reading(k)*INCH for k in keys)
    bottom = reading('CH-006')*INCH
    return outside, inside, bottom, bottom+height


def fit_portals(parts):
    """Stack the inherited bearing plate, sill and post shoe on the local rail top."""
    for end in ['front','rear']:
        members = [p for p in parts if p.get('group')=='portal' and
                   ('Rear study' in p['label']) == (end=='rear')]
        sill, = [p for p in members if 'transverse sill' in p['label']]
        top = rail(end)[3]+CONFIG['seatThicknessM']
        depth = sill['section'][1]
        for point in sill['points']:
            point[2] = top+depth/2
        for post in (p for p in members if 'corner post' in p['label']):
            min(post['points'], key=lambda p:p[2])[2] = top+depth+CONFIG['shoeThicknessM']
