"""Register the two existing visual tote groups to the surveyed rear bumper."""
import numpy as np

from dj_panel_layout import node_matrix
from survey_deck import mesh_bounds, set_matrix


def register_totes(model, rear_shift):
    doc = model.doc
    scene = doc['scenes'][doc.get('scene', 0)]
    body, = [doc['nodes'][i] for i in scene['nodes'] if doc['nodes'][i]['name'] == 'BAAABS_BODY']
    world = node_matrix(body)
    local_shift = np.linalg.solve(world[:3,:3], [rear_shift, 0, 0])
    # Include each rim, insert and its visible contents in the same rigid move.
    parts = ('tote_', 'yellow_rim_', 'wood_insert_clearance_hole', 'source_cylinder_envelope')
    bounds = []
    for side in ('Left', 'Right'):
        selected = [doc['nodes'][i] for i in body['children']
                    if doc['nodes'][i]['name'].startswith(tuple(side+'_'+p for p in parts))]
        if len(selected) != 11:
            raise ValueError(f'Incomplete {side} tote assembly')
        for node in selected:
            matrix = node_matrix(node)
            matrix[:3,3] += local_shift
            set_matrix(node, matrix)
            node.setdefault('extras', {})['display_tote'] = side
            bounds.append(mesh_bounds(model, node, world @ matrix))
    bounds = np.array(bounds)
    scene['extras']['tote_fit'] = {
        'datum': 'Inherited tote station relative to the rear bumper; visual placement only',
        'delta_world_x_m': float(rear_shift),
        'inspection_target_m': ((bounds[:,0].min(axis=0) + bounds[:,1].max(axis=0))/2).tolist(),
    }
