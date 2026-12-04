#!/usr/bin/env python3
"""Export the stock, each registered panel, and the vehicle with physical through-holes."""
import argparse
import copy
import json
from pathlib import Path
import runpy
import struct
import time

import numpy as np

from dj_panel_layout import sheet_sources
from panel_skin import CONFIG
from perforated_stock import cell_mesh, cut_sheet, instanced_cut, stock_outline


Model = runpy.run_path(str(Path(__file__).with_name('build-animated-eyes.py')))['Model']
INSTANCING = 'EXT_mesh_gpu_instancing'


class GeometryFile:
    """The cell is shared across every material; each cut owns only its edges and translations."""

    def __init__(self, spec, cell, base=None):
        self.doc = base.doc if base else {
            'asset': {'version': '2.0', 'generator': 'BAAABS physical stock cutter'},
            'buffers': [], 'bufferViews': [], 'accessors': [], 'nodes': [], 'meshes': [],
            'materials': [], 'scene': 0, 'scenes': [{'nodes': []}],
        }
        self.bin = base.bin if base else bytearray()
        self.cell = cell
        self.cell_accessors = None
        self.cell_by_material = {}
        self.doc['asset'].setdefault('extras', {})['physicalStock'] = {
            'itemNumber': spec['stock']['itemNumber'], 'units': 'metres',
            'sourceURL': spec['sourceURL'], 'holeDiameterInches': spec['holeDiameterInches'],
            'nearestCenterInches': spec['nearestCenterInches'], **spec['stock'],
        }

    def append(self, table, item):
        self.doc[table].append(item)
        return len(self.doc[table]) - 1

    def accessor(self, values, is_index=False):
        a = np.asarray(values)
        if is_index:
            # 65535 and 4294967295 are glTF primitive-restart sentinels.
            component = 5123 if a.max() < 65535 else 5125
            fmt = '<u2' if component == 5123 else '<u4'
            a = a.reshape(-1)
        else:
            component, fmt = 5126, '<f4'
        a = np.ascontiguousarray(a, dtype=fmt)
        self.bin.extend(bytes(-len(self.bin) % 4))
        view = self.append('bufferViews', {
            'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': a.nbytes,
            'target': 34963 if is_index else 34962,
        })
        self.bin.extend(memoryview(a).cast('B'))
        item = {'bufferView': view, 'componentType': component, 'count': len(a),
                'type': 'SCALAR' if is_index else 'VEC3'}
        if not is_index:
            item.update(min=a.min(axis=0).tolist(), max=a.max(axis=0).tolist())
        return self.append('accessors', item)

    def surface(self, geometry):
        vertices, faces = geometry
        return {'attributes': {'POSITION': self.accessor(vertices)}, 'indices': self.accessor(faces, True)}

    def add_mesh(self, name, primitive, material):
        return self.append('meshes', {'name': name, 'primitives': [dict(primitive, material=material)]})

    def add_cut(self, name, material, stock_to_local, centers, border):
        children = []
        if len(centers):
            for key in ('extensionsUsed', 'extensionsRequired'):
                extensions = self.doc.setdefault(key, [])
                if INSTANCING not in extensions:
                    extensions.append(INSTANCING)
            if self.cell_accessors is None:
                self.cell_accessors = self.surface(self.cell)
            if material not in self.cell_by_material:
                self.cell_by_material[material] = self.add_mesh('Perforated cell', self.cell_accessors, material)
            xyz = np.zeros((len(centers), 3), dtype='<f4')
            xyz[:, :2] = centers
            children.append(self.append('nodes', {
                'name': name + ' complete punches', 'mesh': self.cell_by_material[material],
                'extensions': {INSTANCING: {'attributes': {'TRANSLATION': self.accessor(xyz)}}},
            }))
        if len(border[1]):
            mesh = self.add_mesh(name + ' cut boundary', self.surface(border), material)
            children.append(self.append('nodes', {'name': name + ' cut boundary', 'mesh': mesh}))
        if not children:
            raise ValueError(f'{name} left no metal in its cut contour')
        return self.append('nodes', {
            'name': name, 'matrix': stock_to_local.T.ravel().tolist(), 'children': children,
            'extras': {'stockCut': True, 'completeCells': len(centers)},
        })

    def save(self, path):
        self.doc['buffers'] = [{'byteLength': len(self.bin)}]
        data = json.dumps(self.doc, separators=(',', ':'), allow_nan=False).encode()
        data += b' ' * (-len(data) % 4)
        pad = bytes(-len(self.bin) % 4)
        n = len(self.bin) + len(pad)
        # Stream the binary chunk so the full assembly never needs a second copy.
        with path.open('wb') as f:
            f.write(struct.pack('<IIIII', 0x46546c67, 2, 28 + len(data) + n, len(data), 0x4e4f534a))
            f.write(data)
            f.write(struct.pack('<II', n, 0x004e4942))
            f.write(self.bin)
            f.write(pad)


def stock_frame(cut):
    world = np.eye(4)
    world[:3, :3] = np.column_stack([cut[k] for k in ('uAxis', 'vAxis', 'normal')])
    world[:3, 3] = cut['origin']
    if not np.allclose(world[:3, :3].T @ world[:3, :3], np.eye(3), atol=1e-8):
        raise ValueError('Stock mounting frame must preserve lengths and angles')
    return world


def export_models(proxy, output):
    started = time.monotonic()
    spec = json.loads(CONFIG.read_text())
    cell = cell_mesh(spec)
    source = Model(proxy)
    panels = sheet_sources(source)
    if not panels:
        raise ValueError('No registered panel meshes in input vehicle')
    vehicle = GeometryFile(spec, cell, source)
    panels_dir = output / 'perforated-panels'
    panels_dir.mkdir(parents=True, exist_ok=True)
    stock = GeometryFile(spec, cell)
    stock.doc['materials'].append({
        'name': spec['name'] + ' · mill finish', 'doubleSided': True,
        'pbrMetallicRoughness': {'roughnessFactor': spec['bareSteel']['roughness'],
                                 'metallicFactor': spec['bareSteel']['metallic']},
    })
    desc = f"{spec['stock']['widthInches']} × {spec['stock']['lengthInches']} in master sheet"
    master = stock.add_cut(desc, 0, np.eye(4),
                           *instanced_cut(stock_outline(spec), (), spec))
    stock.doc['scenes'][0]['nodes'] = [master]
    stock.save(output / 'perforated-stock.glb')

    total_centers = cuts = panel_bytes = 0
    for pid, src in sorted(panels.items()):
        node = vehicle.doc['nodes'][src['node']]
        registered_cuts = src['prim']['extras']['stockCuts']
        if not registered_cuts:
            raise ValueError(f'Missing stock cuts for {pid}')
        # Retain the installed node and its selectable identity; remove only the flat backing.
        node.pop('mesh')
        inverse = np.linalg.inv(src['world'])
        piece = GeometryFile(spec, cell)
        piece.doc['materials'].append(copy.deepcopy(vehicle.doc['materials'][src['material']]))
        piece.doc['asset']['extras']['panel_id'] = pid
        part_nodes = []
        for i, cut in enumerate(registered_cuts, start=1):
            if cut.get('solidSheet'):
                piece.doc['asset']['extras']['physicalStock'] = {**spec['solidHooves'],
                    'thicknessInches': spec['stock']['thicknessInches'], 'openAreaFraction': 0, 'units': 'metres'}
            centers, border = cut_sheet(cut, spec)
            mounting = inverse @ stock_frame(cut)
            name = f'{pid} blank {i}'
            part_nodes.append(piece.add_cut(name, 0, mounting, centers, border))
            sub_cut = vehicle.add_cut(name, src['material'], mounting, centers, border)
            node.setdefault('children', []).append(sub_cut)
            total_centers += len(centers)
            cuts += 1
        piece.doc['scenes'][0] = {'name': 'Viewer local', 'nodes': part_nodes}
        # Some historical parent nodes uniformly scale the head. The viewer installs
        # these mesh-local files back under those nodes. Offer a second, true-size
        # scene to standalone downloaders when a parent scale was compensated.
        parent_axes = src['world'][:3, :3]
        if not np.allclose(parent_axes.T @ parent_axes, np.eye(3), atol=1e-7):
            metric = []
            for root in part_nodes:
                local = piece.doc['nodes'][root]
                mounted = src['world'] @ np.array(local['matrix']).reshape(4, 4).T
                # glTF scenes must be disjoint node trees. The two coordinate
                # frames can safely reuse all mesh and instance accessors.
                children = [piece.append('nodes', copy.deepcopy(piece.doc['nodes'][j]))
                            for j in local['children']]
                metric.append(piece.append('nodes', dict(local, children=children,
                                                         matrix=mounted.T.ravel().tolist())))
            piece.doc['scene'] = len(piece.doc['scenes'])
            piece.doc['scenes'].append({'name': 'Physical size', 'nodes': metric})
        path = panels_dir / f'{pid}.glb'
        piece.save(path)
        panel_bytes += path.stat().st_size
    assembly = output / 'perforated-assembly.glb'
    vehicle.save(assembly)
    print(f'{len(panels)} panels, {cuts} stock cuts, {total_centers:,} complete punched cells; '
          f'{panel_bytes/1e6:.1f} MB individual assets, {assembly.stat().st_size/1e6:.1f} MB vehicle, '
          f'{time.monotonic()-started:.0f} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('proxy_glb', type=Path)
    parser.add_argument('output_dir', type=Path)
    args = parser.parse_args()
    export_models(args.proxy_glb, args.output_dir)
