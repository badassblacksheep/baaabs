"""Rigid cuts from McNICHOLS stock. All public coordinates and meshes are in metres.

Stock +u follows its long straight punch rows; +v crosses the rows. The front is
z=0. Full hex-stagger cells share one mesh; only the perimeter and service cuts
need unique geometry. NumPy is the only dependency, including inside Blender.
"""
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path

import numpy as np


INCH = 0.0254
EPS = 1e-11
ROUND_DIGITS = 10
CIRCLE_SEGMENTS = 24
SPEC_FILE = Path(__file__).resolve().parents[1] / "site/assets/panel-skin.json"


@lru_cache(maxsize=1)
def _active_spec():
    return json.loads(SPEC_FILE.read_text())


@dataclass(frozen=True)
class Stock:
    length: float
    width: float
    thickness: float
    pitch: float
    radius: float
    min_margin: float

    @property
    def row_step(self):
        return self.pitch * math.sqrt(3) / 2

    @property
    def rows(self):
        return 1 + math.floor((self.width - 2*(self.radius + self.min_margin)) / self.row_step)

    @property
    def first_row(self):
        return (self.width - (self.rows - 1)*self.row_step) / 2


def stock_dimensions(spec=None):
    """Physical dimensions and lattice origin of the configured stock, in metres."""
    if isinstance(spec, Stock):
        return spec
    spec = _active_spec() if spec is None else spec
    s = spec['stock']
    return Stock(s['lengthInches']*INCH, s['widthInches']*INCH, s['thicknessInches']*INCH,
                 spec['nearestCenterInches']*INCH, spec['holeDiameterInches']*INCH/2,
                 (s.get('sideMarginInches') or 0)*INCH)


def solid_hoof(spec, panel_id):
    solid = spec.get('solidHooves')
    return solid if solid and panel_id.startswith(solid['panelPrefix']) else None


def solid_weight_lb_ft2(spec):
    return spec['stock']['thicknessInches'] * INCH * spec['solidHooves']['densityKgPerM3'] * .3048**2 / .45359237


def stock_outline(spec=None):
    s = stock_dimensions(spec)
    return np.array([[0, 0], [s.length, 0], [s.length, s.width], [0, s.width]])


def _cross(a, b):
    return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]


def _area(loop):
    if len(loop)<3:
        return 0.
    local = loop-loop[0]
    return _cross(local, np.roll(local, -1, axis=0)).sum()/2


def _ccw(loop):
    poly = np.asarray(loop, dtype=float)
    return poly if _area(poly) > 0 else poly[::-1]


def _planes(poly):
    edges = np.roll(poly, -1, axis=0)-poly
    return np.column_stack((-edges[:, 1], edges[:, 0])) / np.linalg.norm(edges, axis=1)[:, None]


def _halfplane(poly, origin, normal):
    """Clip a small convex polygon; preserve existing vertices on the cut."""
    distance = (poly-origin) @ normal
    if np.all(distance >= -EPS):
        return poly
    if np.all(distance <= EPS):
        return np.empty((0, 2))
    out = []
    for i, p in enumerate(poly):
        j = (i+1) % len(poly)
        a, b = distance[i], distance[j]
        if a >= -EPS:
            out.append(p)
        if (a > EPS and b < -EPS) or (a < -EPS and b > EPS):
            out.append(p + (poly[j]-p)*(a/(a-b)))
    return np.array(out).reshape(-1, 2)


@dataclass
class Placement:
    origin: np.ndarray
    u_axis: np.ndarray
    v_axis: np.ndarray
    normal: np.ndarray
    outline: np.ndarray
    holes: tuple

    def to_world(self, points):
        pts = np.asarray(points)
        world = self.origin + pts[..., :2] @ np.array([self.u_axis, self.v_axis])
        if pts.shape[-1] == 3:
            world = world + pts[..., 2:3]*self.normal
        return world

    def to_stock(self, world):
        return (np.asarray(world)-self.origin) @ np.array([self.u_axis, self.v_axis]).T


def _chart(vertices):
    pts = np.asarray(vertices, dtype=float)
    shifted = pts-pts[0]
    edges = np.roll(pts, -1, axis=0)-pts
    normal = np.cross(shifted, np.roll(shifted, -1, axis=0)).sum(axis=0)
    normal /= np.linalg.norm(normal)
    axis = edges[np.argmax(np.round(np.linalg.norm(edges, axis=1), 10))]
    axis = axis-normal*(axis@normal)
    axis /= np.linalg.norm(axis)
    return pts[0], np.array([axis, np.cross(normal, axis)]), normal


def _orientations(poly, s):
    """All hull-aligned bounding boxes and endpoints of stock-fit angle intervals."""
    i, j = np.triu_indices(len(poly), 1)
    pair = poly[j] - poly[i]
    phi = np.arctan2(pair[:, 1], pair[:, 0])
    lengths = np.linalg.norm(pair, axis=1)
    angles = [phi, phi+np.pi/2]
    for dimension, offset in [(s.length, 0), (s.width, np.pi/2)]:
        mask = lengths >= dimension
        delta = np.arccos(dimension/lengths[mask])
        angles.extend([phi[mask]+offset+delta, phi[mask]+offset-delta])
    # Zero and pi describe the same undirected edge. BLAS roundoff near
    # this seam otherwise reverses the blank order on different machines.
    angles = np.round(np.mod(np.concatenate(angles), np.pi), 12)
    angles[np.isclose(angles, np.pi, atol=1e-11, rtol=0)] = 0
    angles = np.unique(angles)
    angles = np.r_[angles, (angles+np.r_[angles[1:], angles[:1]+np.pi])/2]
    u = np.column_stack((np.cos(angles), np.sin(angles)))
    v = np.column_stack((-u[:, 1], u[:, 0]))
    return u, v, np.ptp(poly@u.T, axis=0), np.ptp(poly@v.T, axis=0)


class MultipleBlanksRequired(ValueError):
    """This rigid contour does not fit the stock in any orientation."""


def place_panel(vertices_m, holes_m=(), spec=None):
    """Rigidly center one planar registered contour on a single stock blank."""
    s = stock_dimensions(spec)
    origin, basis, normal = _chart(vertices_m)
    poly = (np.asarray(vertices_m)-origin) @ basis.T
    u, v, lengths, widths = _orientations(poly, s)
    fit = np.flatnonzero((lengths <= s.length+EPS) & (widths <= s.width+EPS))
    if not len(fit):
        raise MultipleBlanksRequired('Panel needs multiple stock blanks; use place_panel_cuts')
    # Prefer the tighter bounding rectangle, with the longer dimension along u.
    best = min(fit, key=lambda k: (round(lengths[k]*widths[k], 10), round(widths[k], 10), k))
    axes = np.array([u[best], v[best]]) @ basis
    uv = (np.asarray(vertices_m)-origin) @ axes.T
    offset = (np.array([s.length, s.width])-uv.max(axis=0)-uv.min(axis=0))/2
    result = Placement(origin-offset@axes, *axes, normal, uv+offset, ())
    result.holes = tuple(result.to_stock(h) for h in holes_m)
    return result


def place_panel_cuts(vertices_m, holes_m=(), spec=None):
    """Preserve the installed contour and apertures; divide over-width IDs into two blanks."""
    s = stock_dimensions(spec)
    try:
        return (place_panel(vertices_m, holes_m, s),)
    except MultipleBlanksRequired:
        pass
    origin, basis, _ = _chart(vertices_m)
    poly = (np.asarray(vertices_m)-origin) @ basis.T
    holes = [(np.asarray(h)-origin) @ basis.T for h in holes_m]
    u, v, lengths, widths = _orientations(poly, s)
    fit = np.flatnonzero((lengths <= s.length+EPS) & (widths <= 2*s.width+EPS))
    if not len(fit):
        raise ValueError('Contour exceeds two stock blanks')
    best = min(fit, key=lambda k: (round(widths[k], 10), k))
    transverse = v[best]
    lo, hi = np.min(poly@transverse), np.max(poly@transverse)
    target = abs(_area(poly))/2
    left, right = lo, hi
    for _ in range(40):
        mid = (left+right)/2
        section = _halfplane(poly, mid*transverse, -transverse)
        if abs(_area(section)) < target:
            left = mid
        else:
            right = mid
    # Both blanks must fit. Keep one complete punch pitch clear of a service opening.
    intervals = [(hi-s.width, lo+s.width)]
    for opening in holes:
        a, b = np.min(opening@transverse)-s.pitch, np.max(opening@transverse)+s.pitch
        intervals = [(start, end) for l, r in intervals
                     for start, end in [(l, min(r,a)), (max(l,b), r)] if end >= start]
    if not intervals:
        raise ValueError('No stock seam clears the registered service opening')
    cut = min((np.clip(mid,l,r) for l,r in intervals), key=lambda c: abs(c-mid))
    result = []
    for sign in (1, -1):
        child = _halfplane(poly, cut*transverse, sign*transverse)
        child_holes = [h for h, uv in zip(holes_m, holes) if sign*(uv.mean(axis=0)@transverse-cut)>0]
        result.append(place_panel(origin+child@basis, child_holes, s))
    return tuple(result)


def _cell_faces(s):
    """One annulus from the 24-point punch to eight shared cell-edge vertices.

    The midpoint on each horizontal edge matches the next staggered row's corner.
    Adjacent copies thus have matching edges even when assembled into one mesh.
    """
    half_x, half_y = s.pitch/2, s.row_step/2
    rim = np.array([[half_x,0], [half_x,half_y], [0,half_y], [-half_x,half_y],
                    [-half_x,0], [-half_x,-half_y], [0,-half_y], [half_x,-half_y]])
    angles = np.arange(CIRCLE_SEGMENTS)*(2*np.pi/CIRCLE_SEGMENTS)
    punch = s.radius*np.column_stack((np.cos(angles), np.sin(angles)))
    faces = []
    for i in range(len(rim)):
        j = (i+1) % len(rim)
        start = i*CIRCLE_SEGMENTS//8
        end = (i+1)*CIRCLE_SEGMENTS//8
        middle = (start+end)//2
        faces.append((i, j, 8+middle % CIRCLE_SEGMENTS))
        for k in range(start, end):
            anchor = i if k < middle else j
            faces.append((anchor, 8+(k+1) % CIRCLE_SEGMENTS, 8+k))
    return np.vstack((rim, punch)), np.asarray(faces, dtype=np.int32)


def _extrude(uv, top, walls, thickness):
    count = len(uv)
    front = np.column_stack((uv, np.zeros(count)))
    back = front.copy()
    back[:,2] = -thickness
    a, b = walls.T
    faces = np.concatenate((top, top[:,::-1]+count, np.column_stack((a,a+count,b+count)),
                            np.column_stack((a,b+count,b))))
    return np.vstack((front, back)), faces.astype(np.int32, copy=False)


def cell_mesh(spec=None):
    """The rigid, translatable common cell. Cell-to-cell interfaces have no walls."""
    s = stock_dimensions(spec)
    uv, top = _cell_faces(s)
    hole = np.arange(8, len(uv))
    return _extrude(uv, top, np.column_stack((np.roll(hole,-1), hole)), s.thickness)


def _classify(points, polygon):
    """Classify convex groups of points against a convex polygon's halfplanes."""
    inside = np.ones(len(points), dtype=bool)
    outside = np.zeros(len(points), dtype=bool)
    for anchor, n in zip(polygon, _planes(polygon)):
        d = (points[...,0]-anchor[0])*n[0]+(points[...,1]-anchor[1])*n[1]
        inside &= d.min(axis=1) >= -EPS
        outside |= d.max(axis=1) <= EPS
    return inside, outside


def _cells(poly, holes, s):
    pitch, step = s.pitch, s.row_step
    low, high = np.maximum(poly.min(axis=0), 0), np.minimum(poly.max(axis=0), [s.length, s.width])
    first = max(0, math.floor((low[1]-s.first_row)/step-.5))
    last = min(s.rows-1, math.ceil((high[1]-s.first_row)/step+.5))
    row, column = np.meshgrid(np.arange(first,last+1),
                              np.arange(math.floor(low[0]/pitch)-1,math.ceil(high[0]/pitch)+2),
                              indexing='ij')
    row, column = row.ravel(), column.ravel()
    centers = np.column_stack(((column+(row%2)/2)*pitch, s.first_row+row*step))
    corners = centers[:,None,:] + np.array([[-pitch/2,-step/2],[pitch/2,-step/2],
                                            [pitch/2,step/2],[-pitch/2,step/2]])
    # First/last row rectangles include the solid material out to each long edge.
    corners[row==0,:2,1] = 0
    corners[row==s.rows-1,2:,1] = s.width
    inside, outside = _classify(corners, poly)
    for hole in holes:
        cover, miss = _classify(corners, hole)
        inside &= miss
        outside |= cover
    standard = inside & ~outside & (row!=0) & (row!=s.rows-1)
    standard &= (corners[:,0,0]>=-EPS) & (corners[:,1,0]<=s.length+EPS)
    # A coincident exterior cut needs a wall even on a complete cell.
    for boundary in (poly, *holes):
        for anchor,n in zip(boundary, _planes(boundary)):
            d = (corners[...,0]-anchor[0])*n[0]+(corners[...,1]-anchor[1])*n[1]
            on_line = (np.abs(d)<=EPS).sum(axis=1)>=2
            standard &= ~on_line
    partial = ~standard & ~outside & (corners[:,1,0]>EPS) & (corners[:,0,0]<s.length-EPS)
    return centers[standard], centers[partial], row[partial]


def _clip_to(poly, boundary, normals):
    for a,n in zip(boundary, normals):
        poly = _halfplane(poly, a, n)
        if len(poly)<3:
            break
    return poly


def _ear_triangles(poly):
    """Triangulate a simple CCW ring; preserve collinear vertices on joined edges."""
    idx = list(range(len(poly)))
    tris = []
    while len(idx)>3:
        for j,b in enumerate(idx):
            a,c = idx[j-1],idx[(j+1)%len(idx)]
            triangle = poly[[a,b,c]]
            if _cross(poly[b]-poly[a],poly[c]-poly[a]) <= EPS**2:
                continue
            other = [poly[k] for k in idx if all(np.linalg.norm(poly[k]-p)>EPS for p in triangle)]
            if other:
                sides = np.roll(triangle,-1,axis=0)-triangle
                distances = _cross(sides, np.asarray(other)[:,None,:]-triangle)
                if np.any(np.all(distances >= -EPS**2, axis=1)):
                    continue
            tris.append(triangle)
            idx.pop(j)
            break
        else:
            raise ValueError('Unable to triangulate a service-opening cut')
    if len(idx)==3:
        tris.append(poly[idx])
    return tris


def _segment_interval(a, b, anchors, normals):
    """Closed parametric interval of segment a→b inside a convex contour."""
    d0 = ((a-anchors)*normals).sum(axis=1)
    d1 = ((b-anchors)*normals).sum(axis=1)
    if np.any((d0 < -EPS) & (d1 < -EPS)):
        return None
    enter = (d0 < -EPS) & (d1 >= -EPS)
    leave = (d0 >= -EPS) & (d1 < -EPS)
    lo = max(0., np.max(d0[enter]/(d0[enter]-d1[enter]), initial=0.))
    hi = min(1., np.min(d0[leave]/(d0[leave]-d1[leave]), initial=1.))
    return (lo,hi) if lo<hi else None


def _difference(subject, hole, normals):
    """Difference of a small convex face and a convex service aperture.

    Clip finite contour segments in both directions, then trace the remaining
    boundary. Extending aperture edges as infinite cuts would create T-junctions
    in adjacent triangles, and false side walls through continuous metal.
    """
    subject_normals = _planes(subject)
    if np.all(((subject[:,None,:]-hole)*normals).sum(axis=2)>=-EPS):
        return []
    intersection = _clip_to(subject, hole, normals)
    if len(intersection)<3 or abs(_area(intersection))<=EPS**2:
        return [subject]
    if np.all(((hole[:,None,:]-subject)*subject_normals).sum(axis=2)>EPS):
        i,j = np.unravel_index(np.argmin(np.linalg.norm(subject[:,None,:]-hole,axis=2)),
                               (len(subject),len(hole)))
        outside, opening = np.roll(subject,-i,axis=0), np.roll(hole,-j,axis=0)
        bridged = np.vstack((outside[:1], opening[:1], opening[:0:-1], opening[:1], outside))
        return _ear_triangles(bridged)
    segments = {}
    def add_segment(a,b):
        start,end = tuple(a.round(ROUND_DIGITS)),tuple(b.round(ROUND_DIGITS))
        if start!=end:
            # Opposite coincident edges cancel if two contours touch along an edge.
            if segments.get(end)==start:
                del segments[end]
            else:
                segments[start]=end
    for a,b in zip(subject,np.roll(subject,-1,axis=0)):
        interval = _segment_interval(a,b,hole,normals)
        if interval is None:
            add_segment(a,b)
        else:
            low,high = interval
            add_segment(a,a+(b-a)*low)
            add_segment(a+(b-a)*high,b)
    for a,b in zip(hole,np.roll(hole,-1,axis=0)):
        interval = _segment_interval(a,b,subject,subject_normals)
        if interval is not None:
            low,high = interval
            add_segment(a+(b-a)*high,a+(b-a)*low)
    result=[]
    while segments:
        start,point = segments.popitem()
        ring=[start]
        while point!=start:
            ring.append(point)
            point=segments.pop(point)
        if len(ring)>=3:
            result.extend(_ear_triangles(np.asarray(ring)))
    return result


def _clip_triangles(triangles, polygon):
    """Batch all ordinary perimeter cuts by halfplane. Shared edges stay conforming."""
    for a,n in zip(polygon, _planes(polygon)):
        if not len(triangles):
            break
        distances = (triangles[...,0]-a[0])*n[0] + (triangles[...,1]-a[1])*n[1]
        distances[np.abs(distances)<=EPS] = 0
        masks = (distances>=0) @ np.array([1,2,4])
        pieces = [triangles[masks==7]]
        for i in range(3):
            for single_inside in (True,False):
                mask = 1<<i if single_inside else 7-(1<<i)
                subset = masks==mask
                if not np.any(subset):
                    continue
                p,q,r = np.moveaxis(triangles[subset][:,[i,(i+1)%3,(i+2)%3]],1,0)
                dp,dq,dr = distances[subset][:,[i,(i+1)%3,(i+2)%3]].T
                pq = p+(q-p)*(dp/(dp-dq))[:,None]
                pr = p+(r-p)*(dp/(dp-dr))[:,None]
                if single_inside:
                    pieces.append(np.stack((p,pq,pr),axis=1))
                else:
                    pieces.extend((np.stack((pq,q,r),axis=1),np.stack((pq,r,pr),axis=1)))
        triangles = np.concatenate(pieces)
    valid = _cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]) > EPS**2
    return triangles[valid]


def _indexed(points, single_precision=False):
    coords = np.ascontiguousarray(np.round(points, ROUND_DIGITS))
    coords[coords==0] = 0  # Normalize negative zero before comparing byte strings.
    key_points = coords.astype(np.float32) if single_precision else coords
    keys = key_points.view(np.dtype((np.void,key_points.dtype.itemsize*coords.shape[1]))).ravel()
    _, keep, ids = np.unique(keys,return_index=True,return_inverse=True)
    return coords[keep], ids


def _export_topology(xyz, faces, repair_slivers=False):
    # A cut grazing a vertex can make a sliver narrower than a glTF POSITION ulp.
    # Weld at exported precision, retaining doubles for the installed transformation.
    xyz,ids = _indexed(xyz, single_precision=True)
    tri = ids[faces].astype(np.int32)
    distinct = (tri[:,0]!=tri[:,1]) & (tri[:,0]!=tri[:,2]) & (tri[:,1]!=tri[:,2])
    tri = tri[distinct]
    if repair_slivers:
        # If three distinct exported points become collinear, split the triangle
        # on the other side of its longest edge at the middle point. Both faces
        # then have area while the perimeter and welded vertices are unchanged.
        points = xyz.astype(np.float32)[tri]
        normals = np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0])
        top = np.all(points[:,:,2]==0,axis=1)
        bottom = np.all(points[:,:,2]<0,axis=1)
        inverted = (top & (normals[:,2]<0)) | (bottom & (normals[:,2]>0))
        for i in np.flatnonzero(np.all(normals==0,axis=1) | inverted):
            edge = np.argmax(np.linalg.norm(points[i]-np.roll(points[i],-1,axis=0),axis=1))
            a,b,middle = np.roll(tri[i],-edge)
            neighbors = np.flatnonzero(np.any(tri==a,axis=1) & np.any(tri==b,axis=1))
            neighbors = neighbors[neighbors!=i]
            if len(neighbors)!=1:
                raise ValueError('A collapsed triangle does not share its longest edge')
            j = neighbors[0]
            opposite, = tri[j][(tri[j]!=a) & (tri[j]!=b)]
            tri[i],tri[j] = (b,middle,opposite),(middle,a,opposite)
    return xyz,tri


def _exposed_edges(faces, vertex_count):
    edges = np.concatenate((faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,0]]))
    ids = np.minimum(edges[:,0],edges[:,1]).astype(np.int64)*vertex_count+np.maximum(edges[:,0],edges[:,1])
    _, indices, counts = np.unique(ids, return_index=True, return_counts=True)
    return edges[indices[counts==1]]


def _real_walls(uv, edges, boundaries):
    a,b = uv[edges[:,0]],uv[edges[:,1]]
    # A free diagonal boundary always belongs to a punch, contour or service cut.
    # Axis-aligned boundaries can also be interfaces with instanced full cells.
    real = np.all(np.abs(b-a)>EPS,axis=1)
    mid = (a+b)/2
    tol = 3./10**ROUND_DIGITS
    for poly in boundaries:
        for p,q in zip(poly,np.roll(poly,-1,axis=0)):
            axis = (q-p)/np.linalg.norm(q-p)
            near = (np.abs(_cross(a-p,axis))<=tol) & (np.abs(_cross(b-p,axis))<=tol)
            station = (mid-p)@axis
            real |= near & (station>=-tol) & (station<=np.linalg.norm(q-p)+tol)
    return edges[real]


def _trimmed_cells(centers, rows, poly, holes, s):
    cell, faces = _cell_faces(s)
    uv = centers[:,None,:]+cell
    # Only the exterior ring changes in the margin rows. Holes retain their centers.
    uv[np.ix_(rows==0,[5,6,7],[1])] = 0
    uv[np.ix_(rows==s.rows-1,[1,2,3],[1])] = s.width
    triangles = _clip_triangles(uv[:,faces].reshape(-1,3,2),poly)
    for hole in holes:
        inside, outside = _classify(triangles,hole)
        cuts = []
        normals = _planes(hole)
        for tri in triangles[~inside & ~outside]:
            cuts.extend(_difference(tri,hole,normals))
        triangles = np.concatenate([triangles[outside],np.asarray(cuts).reshape(-1,3,2)])
    uv, ids = _indexed(triangles.reshape(-1,2))
    top = ids.reshape(-1,3)
    area = _cross(uv[top[:,1]]-uv[top[:,0]],uv[top[:,2]]-uv[top[:,0]])
    top = top[area>EPS**2]
    walls = _real_walls(uv,_exposed_edges(top,len(uv)),(poly,*holes))
    return _extrude(uv,top,walls,s.thickness)


def cut_sheet(cut, spec):
    if not cut.get('solidSheet'):
        return instanced_cut(cut['outline'], cut.get('holes', ()), spec)
    # All registered hoof blanks are convex and have no service apertures.
    if cut.get('holes'):
        raise ValueError('Solid hoof contour has an unexpected internal aperture')
    poly = _ccw(cut['outline'])
    ids = np.arange(len(poly), dtype=np.int32)
    top = np.column_stack([np.zeros(len(poly)-2, dtype=np.int32), ids[1:-1], ids[2:]])
    walls = np.column_stack([ids, np.roll(ids, -1)])
    return np.empty((0, 2)), _extrude(poly, top, walls, stock_dimensions(spec).thickness)


def instanced_cut(outline, holes=(), spec=None):
    """Return (whole-cell xy translations, (unique xyz vertices, triangle indices)).

    Coordinates are in stock metres at unit scale. Vertices and translations are
    float64 to let callers join shared topology before the final float32 export.
    """
    s = stock_dimensions(spec)
    poly = _ccw(outline)
    holes = tuple(_ccw(hole) for hole in holes)
    if np.any(poly.min(axis=0)<-EPS) or np.any(poly.max(axis=0)>[s.length+EPS,s.width+EPS]):
        raise ValueError('Cut extends outside 48 × 120 inch stock; use place_panel_cuts')
    full,partial,rows = _cells(poly,holes,s)
    return full, _export_topology(*_trimmed_cells(partial,rows,poly,holes,s), repair_slivers=True)


def cut_mesh(outline, holes=(), spec=None):
    """Materialize and weld a watertight cut solid as (float32 XYZ, int32 triangles)."""
    s = stock_dimensions(spec)
    centers, (edge_xyz,edge_faces) = instanced_cut(outline,holes,s)
    cell_xyz, cell_faces = cell_mesh(s)
    offsets = np.column_stack((centers,np.zeros(len(centers))))
    xyz = np.vstack(((cell_xyz[None,:,:]+offsets[:,None,:]).reshape(-1,3),edge_xyz))
    faces = np.vstack(((cell_faces[None,:,:]+(np.arange(len(centers))*len(cell_xyz))[:,None,None]).reshape(-1,3),
                       edge_faces+len(centers)*len(cell_xyz)))
    xyz,faces = _export_topology(xyz, faces)
    return xyz.astype(np.float32), faces


def stock_mesh(spec=None):
    return cut_mesh(stock_outline(spec), spec=spec)
