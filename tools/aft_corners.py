"""Rev 12 crown cuts and detachable trim at the outside faces of the rear guard."""
import copy
import json
from pathlib import Path
import subprocess

import numpy as np

from panel_patterns import clip, points, set_contour

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'site'
RELEASE = json.loads((SITE/'assets/vehicle-release.json').read_text())
DESIGN = json.loads((SITE/RELEASE['floor']).read_text())
CROWN = DESIGN['crownFit']
ARCHIVE = SITE/'structural/floor-09/panel-layout.json'


def raw_recipe(aft):
    command = ['node', str(ROOT/'tools/floor09-recipe.mjs')]
    return json.loads(subprocess.check_output(command + (['--aft-corners'] if aft else [])))


def trim_crowns(parts, previous, originals, bumper):
    """Clip installed and historical face coordinates with identical edge fractions."""
    corner = raw_recipe(True)['corner']
    offset = corner['guardHalf'] + corner['reveal']
    xcut = bumper + corner['rear'] + offset
    ycut = corner['outer'] + offset
    scraps = {}
    for pid, return_id in CROWN['sheets'].items():
        parent = parts[pid]
        sign = -1 if parent['side'] == 'Driver' else 1
        source = np.asarray(originals[pid]['vertices_m'])
        paired = np.column_stack((parent['vertices_m'], source))
        at_x = np.array([xcut,0,0,0,0,0])
        at_y = np.array([0,sign*ycut,0,0,0,0])
        along = np.array([1,0,0,0,0,0])
        outboard = np.array([0,sign,0,0,0,0])
        front = clip(paired, at_x, along, -1)
        tail = clip(paired, at_x, along, 1)
        strip = clip(front, at_y, outboard, 1)
        scrap = clip(front, at_y, outboard, -1)
        if any(len(p)<3 for p in (tail,strip,scrap)):
            raise ValueError(f'{pid} does not reach both outer faces of the rear corner')
        scraps[pid] = np.round(scrap[:,3:],10).tolist()
        for new_id, label, loop in [(pid,'aft',tail),(return_id,'outboard return',strip)]:
            child = copy.deepcopy(parent)
            name = parent['name']+' · '+label
            child.update(id=new_id,name=name,object_name=new_id+' | '+name,highlight_material='Panel_'+new_id)
            # Retain the original full blank as the comparison in the workshop.
            if new_id != pid:
                previous[new_id] = copy.deepcopy(previous[pid])
                child['split_from_id'] = pid
            set_contour(child, loop[:,:3])
            child['source_faces'] = [dict(source=pid,vertices_m=np.round(loop[:,3:],10).tolist())]
            child['vertex_average_m'] = points([loop[:,:3].mean(axis=0)])[0]
            parts[new_id] = child
    return scraps


def add_crown_clips(recipe, bumper):
    """Put each concept clip in contact with its post face and its sloping sheet."""
    corner = recipe['corner']
    pieces = {p['id']:p for p in json.loads(ARCHIVE.read_text())['pieces']}
    for pid in CROWN['sheets']:
        vertices = np.asarray(pieces[pid]['vertices_m'])
        origin = vertices[0]
        normal = np.cross(vertices[1]-origin, vertices[2]-origin)
        sign = np.sign(origin[1])
        inner = corner['outer']+corner['guardHalf']
        tip = inner+corner['reveal']+corner['clipOverlap']
        def point(x, radial):
            dx, dy = x+bumper-origin[0], sign*radial-origin[1]
            z = origin[2] - (normal[0]*dx + normal[1]*dy)/normal[2]
            return [x,sign*radial,z]
        a,b = [corner['rear']+s*corner['guardHalf'] for s in (-1,1)]
        side = 'Driver' if sign<0 else 'Passenger'
        def plate(name, corners, down):
            recipe['parts'].append(dict(kind='polygon', layer='guard', group='crown clip', pose='event',
                                        label=side+' crown clip · '+name, thickness=corner['clipThickness'],
                                        points=corners, down=down))
        contact = [point(a,inner),point(b,inner)]
        plate('sheet tab', [*contact,point(b,tip),point(a,tip)], [0,0,-1])
        leg = np.array(contact) - [0,0,corner['clipOverlap']]
        plate('post tab', [*contact,leg[1].tolist(),leg[0].tolist()], [0,sign,0])
