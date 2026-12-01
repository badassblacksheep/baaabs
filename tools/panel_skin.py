"""Photographic material for registered detachable sheets; all distances in metres after calibration."""
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import zlib

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import sheet_sources, transform_points

ASSETS = Path(__file__).resolve().parents[1] / 'site/assets'
CONFIG = ASSETS / 'panel-skin.json'


def tile_period(spec):
    # In this photo the straight rows of nearest neighbours run vertically.
    pitch = spec['nearestCenterInches'] * .0254
    return pitch * np.array([math.sqrt(3), 1]) * spec['photo']['rectangularRepeats']


def calibration_digest(spec):
    # Trace the tile to the input pixels and the settings that affect its samples.
    settings = {key:spec[key] for key in ('photo','holeDiameterInches','nearestCenterInches','lattice')}
    settings.update(maskVersion=2, alphaCutoff=spec['alphaCutoff'])
    if 'coating' in spec:
        settings.update(maskVersion=3, coating=spec['coating'])
    return hashlib.sha256((ASSETS / spec['reference']).read_bytes()
                          + json.dumps(settings, sort_keys=True).encode()).hexdigest()


def make_tile(spec):
    """Sample whole lattice cells from the owner's photo, retaining its mill finish and cut edges."""
    photo = spec['photo']
    decoded = subprocess.check_output(['ffmpeg', '-loglevel', 'error', '-i', str(ASSETS / spec['reference']),
                                       '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'ppm', 'pipe:1'])
    _, dimensions, _, pixels = decoded.split(b'\n', 3)
    width, height = map(int, dimensions.split())
    pixels = np.frombuffer(pixels, np.uint8).reshape(height, width, 3)
    n = photo['tileResolution']
    y, x = (np.indices((n, n)) + .5) / n
    cols, rows = photo['rectangularRepeats']
    x *= math.sqrt(3) * cols
    y *= rows
    # The two sublattices share one rectangular repeat. Mask to the specified punched diameter.
    distance = np.full_like(x, np.inf)
    nearest_x, nearest_y = np.zeros_like(x), np.zeros_like(y)
    for offset in (0, .5):
        dx = ((x / math.sqrt(3) - offset + .5) % 1 - .5) * math.sqrt(3)
        dy = (y - offset + .5) % 1 - .5
        d = np.hypot(dx, dy)
        closer = d < distance
        nearest_x[closer], nearest_y[closer] = dx[closer], dy[closer]
        distance = np.minimum(distance, d)
    radius = .5 * spec['holeDiameterInches'] / spec['nearestCenterInches']
    alpha = np.clip(.5 + (distance - radius) * n / rows, 0, 1)
    ox, oy = photo['firstHoleCenterPx']
    # Register the photographed punch edge to the specified aperture. Keep cell
    # boundaries fixed so the staggered pattern remains seamless when repeated.
    original_radius = photo.get('sourceHoleRadiusInPitches', radius)
    shift = (original_radius - radius) * np.clip((.5-distance)/(.5-radius), 0, 1)
    inv_distance = 1 / np.maximum(distance, 1e-9)
    sx = ox + (x + nearest_x * inv_distance * shift) * photo['nearestCenterPx']
    sy = oy + (y + nearest_y * inv_distance * shift) * photo['nearestCenterPx']
    ix, iy = sx.astype(int), sy.astype(int)
    fx, fy = (sx-ix)[...,None], (sy-iy)[...,None]
    color = (1-fy)*((1-fx)*pixels[iy,ix] + fx*pixels[iy,ix+1]) + fy*((1-fx)*pixels[iy+1,ix] + fx*pixels[iy+1,ix+1])
    if coating := spec.get('coating'):
        # The opaque coat mutes mill markings. Retain measured surface grain
        # and a narrow directional edge on the metal side of each opening.
        luminance = color @ np.array([.2126,.7152,.0722])
        web_level = np.median(luminance[distance > radius+.05])
        edge = np.exp(-np.maximum(distance-radius, 0) / coating['rimWidthInPitches'])
        facing = (.6*nearest_x - .8*nearest_y) * inv_distance
        painted = (web_level + coating['grainContrast']*(luminance-web_level))
        painted *= 1 + coating['rimContrast'] * edge * facing
        color = np.repeat(painted[..., None], 3, axis=2)
    # The threshold contour remains exactly the punched radius. Lowering the threshold
    # closes each aperture continuously as the holes become too fine to resolve.
    cutoff = spec['alphaCutoff']
    mask = np.where(distance < radius, cutoff * (distance / radius)**2,
                    np.minimum(1, cutoff + (distance-radius)*n/rows))
    # RGB under a cutout is visible only in the distance treatment. Extend the web
    # colour into it so straight-RGB mipmaps converge to the linear-light average.
    metal = 1 - math.pi * radius**2 / (math.sqrt(3)/2)
    cavity = (metal**(1/2.2) - metal) / (1-metal)
    web = color[alpha == 1].mean(axis=0)
    color = alpha[...,None]*color + (1-alpha[...,None])*web*cavity
    rgba = np.dstack([color, 255*mask]).round().astype(np.uint8)
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind+data))
    raw = b''.join(b'\0' + row.tobytes() for row in rgba)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', n,n,8,6,0,0,0))
            + chunk(b'tEXt', b'calibration\0' + calibration_digest(spec).encode())
            + chunk(b'IDAT', zlib.compress(raw,9)) + chunk(b'IEND', b''))


def sheet_uv(points, triangles, period):
    """Project onto an orthonormal frame in the final sheet plane; preserve metres on sloped faces."""
    edges = points[triangles] - points[triangles[:, :1]]
    normals = np.cross(edges[:,1], edges[:,2])
    normal = normals[np.argmax(np.linalg.norm(normals,axis=1))]
    normal /= np.linalg.norm(normal)
    # Follow the bus length wherever possible, including on mirrored flank panels.
    axis = np.array([1.,0,0]) if abs(normal[0]) < .98 else np.array([0.,0,1.])
    u = axis - np.dot(axis, normal) * normal
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)
    if v[np.argmax(np.abs(v))] < 0:
        v = -v
    uv = points @ np.stack([u,v]).T / period
    return uv - np.floor(uv.min(axis=0))


def apply_panel_skin(model, config=CONFIG):
    spec = json.loads(config.read_text())
    period = tile_period(spec)
    doc = model.doc
    doc['asset'].setdefault('extras', {})['panelVisibility'] = {
        **spec['viewHeightMeters'], 'alphaCutoff': spec['alphaCutoff']}
    tile = (ASSETS / spec['texture']).read_bytes()
    if b'calibration\0' + calibration_digest(spec).encode() not in tile:
        raise ValueError('Panel texture is stale. Rebuild it with python3 tools/panel_skin.py')
    image = len(doc['images'])
    doc['images'].append({'name': spec['name'], 'bufferView': model.data(tile), 'mimeType': 'image/png'})
    sampler = len(doc.setdefault('samplers', []))
    doc['samplers'].append({'wrapS':10497, 'wrapT':10497, 'magFilter':9729, 'minFilter':9987})
    texture = len(doc['textures'])
    doc['textures'].append({'source':image, 'sampler':sampler})
    for src in sheet_sources(model).values():
        prim = src['prim']
        points = transform_points(read_accessor(model, prim['attributes']['POSITION']), src['world'])
        idx = read_accessor(model, prim['indices']).reshape(-1,3)
        uv = sheet_uv(points, idx, period)
        prim['attributes']['TEXCOORD_0'] = model.accessor(uv.tolist(), 2)
        mat = doc['materials'][src['material']]
        mat.pop('normalTexture', None)
        mat.update(alphaMode='MASK', alphaCutoff=spec['alphaCutoff'], doubleSided=True)
        mat['pbrMetallicRoughness'] = {'baseColorFactor':spec['baseColorFactor'], 'baseColorTexture':{'index':texture},
                                      'metallicFactor':spec['metallic'], 'roughnessFactor':spec['roughness']}
        extras = mat['extras']
        estimate_keys = ('perforation_open_area_nominal','open_area_fraction','perforation_pattern',
                         'gauge','thickness_inches','sheet_thickness_m','specification_status')
        extras['estimating_basis'] = {key:extras.pop(key) for key in estimate_keys if key in extras}
        extras.pop('inspection_translucency', None)
        extras.update(visual_approximation=spec['name'], hole_diameter_inches=spec['holeDiameterInches'],
                      nearest_center_inches=spec['nearestCenterInches'], lattice=spec['lattice'])
        mat['extras']['display_material'] = 'panel-skin.json'


if __name__ == '__main__':
    spec = json.loads(CONFIG.read_text())
    (ASSETS / spec['texture']).write_bytes(make_tile(spec))
