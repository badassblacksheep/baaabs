"""Pack eye flipbooks for the web viewer. Keep the authored meshes, clocks and clips."""
import argparse
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path
import re
import struct

from PIL import Image

GRID = 4
PER_PAGE = GRID ** 2
PREVIEW = 64
FRAME = re.compile(r'(Ovine_fire|Sauron_fire|Hypnotoad_frame)_(\d+)')
GLTF_JSON, GLTF_BIN = 0x4E4F534A, 0x004E4942


def compact(doc, table, refs):
    """Remap only referenced entries, keeping their original order."""
    refs = list(refs)
    indices = sorted({obj[key] for obj, key in refs})
    remap = {old: new for new, old in enumerate(indices)}
    doc[table] = [doc[table][i] for i in indices]
    for obj, key in refs:
        obj[key] = remap[obj[key]]


def texture_refs(obj):
    for key, value in obj.items():
        if isinstance(value, dict):
            if key.endswith('Texture') and 'index' in value:
                yield value, 'index'
            else:
                yield from texture_refs(value)


def build(source, output):
    raw = source.read_bytes()
    json_size = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + json_size])
    binary = memoryview(raw)[28 + json_size:]
    views = doc['bufferViews']
    blocks = [binary[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']] for v in views]

    def append_block(data, **properties):
        index = len(blocks)
        blocks.append(data)
        views.append(dict(buffer=0, byteLength=len(data), **properties))
        return index

    output.parent.mkdir(parents=True, exist_ok=True)
    atlas_dir = output.parent / (output.stem + '-eyes')
    atlas_dir.mkdir(exist_ok=True)
    groups = defaultdict(list)
    for i, image in enumerate(doc['images']):
        match = FRAME.fullmatch(image.get('name', ''))
        if match:
            groups[match[1]].append((int(match[2]), i))
    if not groups:
        raise ValueError('No authored eye frames in ' + str(source))
    # Both eyes share the authored cap UVs. Each atlas cell needs one new copy.
    cell_uvs = {}
    def atlas_uv(index, cell):
        key = index, cell
        if key not in cell_uvs:
            a = doc['accessors'][index]
            assert a['type'] == 'VEC2' and a['componentType'] == 5126
            uv = struct.iter_unpack('<ff', blocks[a['bufferView']])
            x, y = cell % GRID, cell // GRID
            # Keep bilinear samples inside the cell, including the outermost texels.
            def coord(tile, u):
                return (tile + (.5 + u * (PREVIEW - 1)) / PREVIEW) / GRID
            data = b''.join(struct.pack('<ff', coord(x,u), coord(y,v)) for u,v in uv)
            cell_uvs[key] = len(doc['accessors'])
            doc['accessors'].append(dict(bufferView=append_block(data, target=34962),
                componentType=5126, count=a['count'], type='VEC2'))
        return cell_uvs[key]

    by_image = {}
    sampler = len(doc.get('samplers', []))
    doc.setdefault('samplers', []).append(dict(magFilter=9729, minFilter=9729, wrapS=33071, wrapT=33071))
    for mode, frames in groups.items():
        frames.sort()
        assert [f for f, _ in frames] == list(range(len(frames)))
        for start in range(0, len(frames), PER_PAGE):
            page = frames[start:start + PER_PAGE]
            name = f'{mode}-{start // PER_PAGE}'
            preview = Image.new('RGB', (GRID * PREVIEW,) * 2)
            full = None
            for cell, (_, image_index) in enumerate(page):
                with Image.open(BytesIO(blocks[doc['images'][image_index]['bufferView']])) as frame:
                    w, h = frame.size
                    if full is None:
                        full = Image.new('RGB', (GRID * w, GRID * h))
                    x, y = cell % GRID, cell // GRID
                    full.paste(frame, (x * w, y * h))
                    preview.paste(frame.resize((PREVIEW, PREVIEW), Image.Resampling.LANCZOS), (x * PREVIEW, y * PREVIEW))
                by_image[image_index] = (len(doc['materials']), cell)
            # Lossless source pixels for zoomed-in eyes. The browser requests these pages on demand.
            full.save(atlas_dir / (name + '.png'), compress_level=6)
            packed = BytesIO()
            preview.save(packed, format='JPEG', quality=89, subsampling=0)
            doc['images'].append(dict(name=name, mimeType='image/jpeg', bufferView=append_block(packed.getvalue())))
            doc['textures'].append(dict(source=len(doc['images']) - 1, sampler=sampler))
            doc['materials'].append(dict(name='Workshop_equipment_Eye_' + name, doubleSided=True,
                pbrMetallicRoughness=dict(baseColorTexture=dict(index=len(doc['textures'])-1), metallicFactor=0, roughnessFactor=.32),
                extensions={'KHR_materials_unlit': {}}, extras=dict(animated_eye=True, eye_page=name)))

    # Revisions retain superseded geometry outside the active scene. Keep node
    # indices stable for the workshop metadata and omit its unused mesh data.
    reachable = set()
    pending = [n for scene in doc['scenes'] for n in scene['nodes']]
    pending.extend(c['target']['node'] for a in doc['animations'] for c in a['channels'])
    while pending:
        index = pending.pop()
        if index not in reachable:
            reachable.add(index)
            pending.extend(doc['nodes'][index].get('children', []))
    for i, node in enumerate(doc['nodes']):
        if i not in reachable:
            node.pop('mesh', None)
    compact(doc, 'meshes', ((n,'mesh') for n in doc['nodes'] if 'mesh' in n))
    primitives = [p for mesh in doc['meshes'] for p in mesh['primitives']]
    for p in primitives:
        m = doc['materials'][p['material']]
        tex = m.get('pbrMetallicRoughness', {}).get('baseColorTexture')
        target = by_image.get(doc['textures'][tex['index']]['source']) if tex else None
        if target:
            p['material'], cell = target
            attrs = p['attributes']
            attrs['TEXCOORD_0'] = atlas_uv(attrs['TEXCOORD_0'], cell)
    compact(doc, 'materials', ((p,'material') for p in primitives))
    compact(doc, 'textures', (ref for m in doc['materials'] for ref in texture_refs(m)))
    compact(doc, 'images', ((t,'source') for t in doc['textures']))
    refs = [(p,'indices') for p in primitives if 'indices' in p]
    for p in primitives:
        for attrs in [p['attributes'], *p.get('targets', [])]:
            refs.extend((attrs,k) for k in attrs)
    refs.extend((s,k) for a in doc['animations'] for s in a['samplers'] for k in ('input','output'))
    refs.extend((s,'inverseBindMatrices') for s in doc.get('skins',[]) if 'inverseBindMatrices' in s)
    compact(doc, 'accessors', refs)
    compact(doc, 'bufferViews', [(a,'bufferView') for a in doc['accessors'] if 'bufferView' in a]
            + [(i,'bufferView') for i in doc['images'] if 'bufferView' in i])
    # compact() kept the view dictionaries, so identity still identifies their source bytes.
    by_id = {id(view): block for view, block in zip(views, blocks)}
    data = bytearray()
    for view in doc['bufferViews']:
        data.extend(b'\0' * (-len(data) % 4))
        view['byteOffset'] = len(data)
        data.extend(by_id[id(view)])
    doc['buffers'] = [dict(byteLength=len(data))]
    doc['asset']['extras']['eyePages'] = dict(directory=atlas_dir.name, framesPerPage=PER_PAGE,
        previewPixels=PREVIEW, counts={mode:len(frames) for mode,frames in groups.items()})
    body = json.dumps(doc, separators=(',', ':')).encode()
    body += b' ' * (-len(body) % 4)
    data.extend(b'\0' * (-len(data) % 4))
    with output.open('wb') as file:
        file.write(struct.pack('<4sIIII', b'glTF', 2, 28+len(body)+len(data), len(body), GLTF_JSON))
        file.write(body)
        file.write(struct.pack('<II', len(data), GLTF_BIN))
        file.write(data)
    print(f'{source.stat().st_size:,} -> {output.stat().st_size:,} bytes. {sum(map(len,groups.values()))} eye frames.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
