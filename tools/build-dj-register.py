#!/usr/bin/env python3
"""Build the fabrication register from the flat, removable exterior panels."""
import argparse
import copy
import csv
import io
import itertools
import json
import math
from fractions import Fraction
from html import escape
from pathlib import Path
import re
import numpy as np

from skirt_fit import DESIGN as BODY, widen
from body_workshop import review_items
from panel_census import balance
from shell_clearance import trim_panels
from aft_corners import CROWN
from convex_panel_layout import redesign
from paired_sheet_splits import split_to_target
from dj_booth import PANEL_IDS, panel_loops
from flat_panels import use_stored_fit
from survey_fit import LongitudinalFit, fit_sheets
from perforated_stock import place_panel_cuts, solid_hoof, solid_weight_lb_ft2
from panel_patterns import adjacent, area, flat, piece, points, validate_outline, value

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'site'
BASE = ROOT / 'reference/panels/earl-before-dj.json'
SEAMS = ROOT / 'tools/earl-panel-seams.json'
FITTED = ROOT / 'reference/panels/earl-flat-seam-fit.json'
REGISTER = SITE / 'assets/earl-dj-panel-register.csv'
LAYOUT = SITE / 'assets/earl-panel-layout.json'
WORKSHOP = SITE / 'the_build.html'
MATERIALS = SITE / 'panels.html'
INCH = .0254
SQFT = .09290304
LB_PER_KG = 2.20462262185
SKIN = json.loads((SITE / 'assets/panel-skin.json').read_text())
STOCK = SKIN['stock']
MATERIAL = f"{SKIN['name']} (item {STOCK['itemNumber']})"
ALUMINUM = .063 * INCH * 2700 * .60 * LB_PER_KG
# Preserve the registered survey frame and its historical seam choices. Physical
# cuts and their stock dimensions come from place_panel_cuts independently.
SURVEY_ENVELOPE = np.array([119., 59.]) * INCH
DATA_BLOCK = re.compile(r'(?<=const DATA=).*?(?=;\n)')


def pattern_orientation(uv):
    """Minimize the largest fraction of the 119 × 59 in working rectangle.

    A support pair changes when the caliper meets an edge. Between those
    angles an optimum can occur where the two normalized spans are equal.
    Enumerate those crossings for all vertex pairs to avoid an angle grid.
    """
    angles=[0.]
    deltas=[b-a for a,b in itertools.combinations(uv,2) if np.linalg.norm(b-a)>1e-9]
    ratio=SURVEY_ENVELOPE[0]/SURVEY_ENVELOPE[1]
    for dx,dy in deltas:
        theta=math.atan2(dy,dx)
        angles.extend([theta,theta+math.pi/2])
        for qx,qy in deltas:
            for r in (ratio,-ratio):
                angles.append(math.atan2(r*qy-dx,dy+r*qx))
    best=None
    for theta in np.unique(np.round(np.remainder(angles,math.pi),12)):
        theta=theta % math.pi
        cs,sn=math.cos(theta),math.sin(theta)
        rot=np.array([[cs,-sn],[sn,cs]])
        ru=uv@rot
        dims=np.ptp(ru,axis=0)
        if np.all(dims<=SURVEY_ENVELOPE+1e-7):
            rank=(round(max(dims/SURVEY_ENVELOPE),8),round(float(np.prod(dims)),7),round(theta,7))
            if best is None or rank<best[0]:
                best=(rank,rot,ru.min(axis=0),dims)
    if best is None:
        raise ValueError('developed perimeter exceeds the 119 × 59 inch working envelope')
    return best[1:]


def finish(panel):
    uv=np.asarray(panel['flat_vertices_m'])
    validate_outline(uv,panel['id'])
    try:
        rot,shift,dims=pattern_orientation(uv)
    except ValueError as err:
        raise ValueError(f"{panel['id']}: {err}") from err
    old_axes=np.array([panel['u_axis'],panel['v_axis']])
    axes=rot.T@old_axes
    holes=[points(flat(panel,np.array(loop))@rot-shift) for loop in panel['holes_m']]
    xyz=np.asarray(panel['vertices_m'])
    centered=xyz-xyz.mean(axis=0)
    _,_,face_axes=np.linalg.svd(centered,full_matrices=False)
    validate_outline(centered@face_axes[:2].T,panel['id']+' installed face')
    assert all(np.linalg.norm(a-b)>1e-7 for a,b in itertools.combinations(xyz,2)), panel['id']
    actual_area=area(uv)-sum(area(np.asarray(h)) for h in holes)
    assert abs(actual_area-panel['net_area_m2'])<1e-6,panel['id']
    hoof = solid_hoof(SKIN, panel['id'])
    rate = solid_weight_lb_ft2(SKIN) if hoof else STOCK['weightLbPerSqFt']
    panel.update(material=f"{hoof['name']} · {hoof['gauge']} gauge ({hoof['alternateGauge']} gauge alternate)" if hoof else MATERIAL,
                 finish=SKIN['finish'], thickness_in=STOCK['thicknessInches'], stock_weight_lb_ft2=rate,
                 open_area_fraction=0 if hoof else STOCK['openAreaFraction'])
    distances=[np.linalg.norm(a-b) for a,b in adjacent(xyz)]
    perimeter=sum(distances)+sum(np.linalg.norm(a-b) for h in panel['holes_m'] for a,b in adjacent(np.array(h)))
    panel.update(origin_m=points([np.array(panel['origin_m'])+shift@axes])[0],
                 u_axis=points(axes)[0],v_axis=points(axes)[1],
                 flat_vertices_m=points(uv@rot-shift),flat_holes_m=holes,
                 length_m=value(dims[0]),width_m=value(dims[1]),
                 edge_lengths_m=[value(x) for x in distances],cut_perimeter_m=value(perimeter),
                 bare_steel_lb=value(panel['net_area_m2'] / SQFT * rate),
                 tip_span_m=value(max(np.linalg.norm(a-b) for a,b in itertools.combinations(xyz,2))))
    perimeter_ft=perimeter/.3048
    panel['handling_half_lb']=value(panel['bare_steel_lb']+.5*perimeter_ft+2)
    panel['handling_one_lb']=value(panel['bare_steel_lb']+perimeter_ft+2)
    if panel.get('dj_booth') or len(panel['source_faces'])>1 or 'vertices_m' in panel['source_faces'][0]:
        panel['vertex_average_m']=points([xyz.mean(axis=0)])[0]



def describe_stock_cuts(panel):
    stock_size = np.array([STOCK['lengthInches'], STOCK['widthInches']])
    blanks = []
    for placement in place_panel_cuts(panel['vertices_m'], panel['holes_m'], SKIN):
        outline = np.asarray(placement.outline) / INCH
        lo, hi = outline.min(axis=0), outline.max(axis=0)
        if np.any(lo < -1e-5) or np.any(hi > stock_size + 1e-5):
            raise ValueError(f"{panel['id']} cut falls outside the stock sheet")
        blanks.append(dict(length_in=value(hi[0]-lo[0]), width_in=value(hi[1]-lo[1]),
                           margin_in=value(max(0., min(*lo, *(stock_size-hi))))))
    panel.update(stock_piece_count=len(blanks), stock_blanks=blanks,
                 stock_margin_in=min(blank['margin_in'] for blank in blanks))


def build(refit=False):
    original=json.loads(BASE.read_text())
    parts={p['id']:piece(p) for p in original['panels']}
    seams=json.loads(SEAMS.read_text())
    splits=redesign(parts,seams)
    use_stored_fit(parts,FITTED,refit)
    if 'max_seam_fit_mm' in seams:
        for panel in parts.values():
            if panel['seam_fit_adjustment_mm']>seams['max_seam_fit_mm']:
                raise ValueError(f"{panel['id']} exceeds the seam fit allowance")
    survey_fit = LongitudinalFit()
    previous = copy.deepcopy(parts)
    fit_sheets(parts, survey_fit)
    floor = json.loads((SITE / 'structural/floor-09/design.json').read_text())
    omitted = floor['omitCrownIds']
    if len(set(omitted)) != len(omitted) or any(k not in parts or ' Crown ' not in parts[k]['name'] for k in omitted):
        raise ValueError('The Rev 09 exclusion list must contain distinct registered crown sheets')
    if 'panel_count' in seams and len(parts)!=seams['panel_count']:
        raise ValueError(f"Expected {seams['panel_count']} physical sheets, found {len(parts)}")
    sources_by_id = {p['id']:p for p in original['panels']}
    split_steps = split_to_target(parts, previous, sources_by_id, omitted,
                                  json.loads((SITE/'structural/corners-12/panel-layout.json').read_text())['panel_count']-len(CROWN['sheets']), seams.get('aliases',{}))
    removed = set(BODY['removed'])
    if removed != set(CROWN['sheets']) | set(CROWN['sheets'].values()):
        raise ValueError('Expected the two rear crowns and their returns')
    omitted = [*omitted, *CROWN['sheets']]
    widened = widen({k:p for k,p in parts.items() if k not in omitted})
    untrimmed = trim_panels(parts,BODY)
    reserved = set(seams.get('aliases',{})) | removed | set(CROWN['retiredSkirtSplits'])
    census = balance(parts,previous,sources_by_id,omitted,floor['targetPanelCount'],reserved,pattern_orientation)
    daughters = {k for cut in census['cuts'] for k in cut['added']}
    layout=[];panels=[]
    for k in sorted(parts.keys() - set(omitted)):
        p=parts[k]
        prior = previous[k]
        finish(prior)
        finish(p)
        describe_stock_cuts(p)
        if p.get('outline_shape') == 'square':
            p['survey_change'] = 'Trimmed to a centered square'
        elif p.get('outline_shape') == 'rectangle':
            p['survey_change'] = 'Squared to the narrower end'
        elif k in untrimmed:
            p['survey_change'] = 'Trimmed for shell clearance'
        elif k in census['parents'] or k in daughters:
            p['survey_change'] = 'Sheet count adjustment'
        elif k in widened:
            p['survey_change'] = 'Widened skirt'
        else:
            dx = np.asarray(p['vertices_m'])[:,0] - np.asarray(prior['vertices_m'])[:,0]
            p['survey_change'] = 'Resized' if np.ptp(dx) > 1e-6 else ('Repositioned' if max(abs(dx)) > 1e-6 else 'Retained')
        p['previous_blank_in'] = [round(prior[key]/INCH, 3) for key in ('length_m', 'width_m')]
        faces=p.pop('source_faces')
        layout.append(dict(id=k,name=p['name'],vertices_m=p['vertices_m'],holes_m=p['holes_m'],faces=faces))
        panels.append(p)
    sources={f['source'] for record in layout for f in record['faces']}
    original_ids={p['id'] for p in original['panels']}
    omitted_sources={f['source'] for k in omitted for f in parts[k]['source_faces']}
    if sources & omitted_sources or sources | omitted_sources != original_ids:
        raise ValueError(f'Unmapped source facets: {sorted(sources^original_ids)}')
    aliases={k:v for k,v in seams.get('aliases',{}).items() if v not in omitted}
    aliases.update(CROWN['retiredSkirtSplits'])
    for join in census['joins']:
        for retired,survivor in zip(join['retired'],join['kept']):
            aliases = {k:survivor if v==retired else v for k,v in aliases.items()}
            aliases[retired] = survivor
    for retired,survivor in aliases.items():
        if retired in parts or survivor not in parts:
            raise ValueError(f'Invalid historical panel link {retired} → {survivor}')
        parts[survivor].setdefault('prior_ids',[]).append(retired)
    special = [*seams['special_items'], *review_items(panels)]
    if len({i['id'] for i in special} | set(parts)) != len(parts) + len(special):
        raise ValueError('Duplicate ID in the panel register')
    layout=dict(removed=BODY['removed'], crown_returns={}, crown_offcuts_source_m={}, special_items=special, survey_date=survey_fit.date, face_coordinates='Historical source facets before longitudinal fit; vertices_m and holes_m on each piece are the installed geometry.', panel_count=len(layout),pieces=layout,splits=splits,paired_splits=split_steps,census=census,untrimmed=untrimmed,omitted=omitted,aliases=aliases)
    return dict(stock=STOCK,removed=BODY['removed'],special_items=special,revision=f'Earl · longitudinal field fit {survey_fit.date}',survey_date=survey_fit.date,panel_count=len(panels),panels=panels,omitted=omitted,aliases=aliases),layout,original


def regenerated(refit=False):
    html=WORKSHOP.read_text()
    block=DATA_BLOCK.search(html)
    data,layout,original=build(refit)
    panels=data['panels']
    csv_text=io.StringIO(newline='')
    writer=csv.writer(csv_text,lineterminator='\n')
    columns=['Panel ID','Name','Length (in)','Width (in)','Area (sq ft)','Vertices (world meters)',
                     'Material','Thickness (in)','Open area fraction','Bare steel (lb)','With 0.5 lb/ft edging + 2 lb fittings (lb)','With 1 lb/ft edging + 2 lb fittings (lb)','Tip span (in)','Minimum cut-to-stock edge margin (in)','Flat outline (meters)',
                     'Flat holes (meters)','Modeled plane error (mm)','Source faces','Exterior sides','Survey date','Survey fit','Prior length (in)','Prior width (in)','Status','Item type','Stock cut count','Cut blanks length by width (in)']
    writer.writerow(columns)
    for p,item in zip(panels,layout['pieces']):
        writer.writerow([p['id'],p['name'],f"{p['length_m']/INCH:.3f}",f"{p['width_m']/INCH:.3f}",
                         f"{p['net_area_m2']/SQFT:.3f}",json.dumps(p['vertices_m']),p['material'],p['thickness_in'],p['open_area_fraction'],f"{p['bare_steel_lb']:.2f}",
                         f"{p['handling_half_lb']:.2f}",f"{p['handling_one_lb']:.2f}",f"{p['tip_span_m']/INCH:.2f}",f"{p['stock_margin_in']:.3f}",json.dumps(p['flat_vertices_m']),
                         json.dumps(p['flat_holes_m']),f"{p['planarity_error_mm']:.6f}",
                         ', '.join(f['source'] for f in item['faces']),len(p['vertices_m']),data['survey_date'],p['survey_change'],*p['previous_blank_in'],p['status'],'Sheet panel',p['stock_piece_count'],
                         ' | '.join(f"{b['length_in']:.3f} x {b['width_in']:.3f}" for b in p['stock_blanks'])])
    for item in data['special_items']:
        entry = {'Panel ID':item['id'], 'Name':item['name'], 'Item type':'Special item'}
        writer.writerow([entry.get(column, '') for column in columns])
    total=sum(p['net_area_m2'] for p in panels)
    # Measure the glazing aperture on its four original driver-side facets.
    removed=0.
    for panel in original['panels']:
        if panel['id'] in PANEL_IDS:
            loops=panel_loops(panel['vertices_m'])
            removed+=panel['net_area_m2']-sum(area(flat(panel,np.asarray(loop))) for loop in loops)
    values={'area':f'{total:,.2f} m² ({total/SQFT:,.2f} ft²)',
            'removed':f'{removed/SQFT:.2f} ft²','pieces':str(len(panels)),
            'aluminum':f'{total*ALUMINUM:,.0f} lb','steel':f'{sum(p["bare_steel_lb"] for p in panels):,.0f} lb',
            'heaviest':f"{max(p['bare_steel_lb'] for p in panels):.1f} lb",
            'span':f"{max(p['tip_span_m'] for p in panels)/INCH:.1f} in"}
    hoof = SKIN['solidHooves']
    values['hoofStock'] = (f"The six hoof plates use solid {hoof['gauge']}-gauge mild steel at "
                          f"{solid_weight_lb_ft2(SKIN):.2f} lb/ft². "
                          f"{hoof['alternateGauge']}-gauge solid steel is an alternate.")
    values.update(stockLong=f"{max(p['length_m'] for p in panels)/INCH:.2f} in",
                  stockShort=f"{max(p['width_m'] for p in panels)/INCH:.2f} in",
                  singleStock=str(sum(p['stock_piece_count']==1 for p in panels)),
                  multiStock=str(sum(p['stock_piece_count']>1 for p in panels)),
                  weightRate=f"{STOCK['weightLbPerSqFt']} lb/ft²",
                  product=(f"McNICHOLS item {STOCK['itemNumber']} is 20 ga carbon steel, "
                           f"{STOCK['widthInches']:g} × {STOCK['lengthInches']:g} in and {STOCK['thicknessInches']:g} in thick. "
                           f"It has {Fraction(str(SKIN['holeDiameterInches']))} in round holes on "
                           f"{Fraction(str(SKIN['nearestCenterInches']))} in staggered centers at 60°, "
                           f"with {STOCK['openAreaFraction']:.0%} nominal open area."),
                  frameLight=f"{max(p['handling_half_lb'] for p in panels):.1f} lb",
                  frameHeavy=f"{max(p['handling_one_lb'] for p in panels):.1f} lb")
    shapes=('triangles','quadrilaterals','pentagons','hexagons')
    values['shapes']=', '.join(f'{count} {name}' for sides,name in enumerate(shapes,3)
                               if (count:=sum(len(p['vertices_m'])==sides for p in panels)))
    materials=re.sub(r'<a data-stock-source href="[^"]+">', '<a data-stock-source href="'+escape(SKIN['sourceURL'])+'">',
                     MATERIALS.read_text(), count=1)
    for key,val in values.items():
        materials,n=re.subn(rf'(<span data-skin="{key}">).*?(</span>)',lambda m:m[1]+val+m[2],materials)
        assert n==1,key
    print(f'{len(panels)} panel IDs, {sum(p["stock_piece_count"] for p in panels)} stock cuts, {total:.6f} m², {values["heaviest"]} peak steel skin, {values["span"]} maximum tip span')
    payload=json.dumps(data,separators=(',',':'),ensure_ascii=False)
    workshop=html[:block.start()]+payload+html[block.end():]
    workshop=re.sub(r'(<span data-panel-count>).*?(</span>)',lambda m:m[1]+str(len(panels))+m[2],workshop)
    return {WORKSHOP:workshop.encode(),
            REGISTER:csv_text.getvalue().encode(),MATERIALS:materials.encode(),
            LAYOUT:(json.dumps(layout,separators=(',',':'),ensure_ascii=False)+'\n').encode()}


def verify_projection(path, expected):
    """Allow only sub-micron numerical roundoff in serialized register values."""
    current = path.read_bytes() if path.is_file() else b''
    if current == expected:
        return
    stored, fresh = current.decode(), expected.decode()
    if path == WORKSHOP:
        a, b = DATA_BLOCK.search(stored), DATA_BLOCK.search(fresh)
        if not a or not b or stored[:a.start()]+stored[a.end():] != fresh[:b.start()]+fresh[b.end():]:
            raise ValueError('Workshop HTML outside the register differs')
        stored, fresh = a.group(), b.group()
    elif path not in (REGISTER, LAYOUT):
        raise ValueError(f'Outdated {path.name}')
    # Keep IDs, counts, quoted text, row order and markup exact. A formatted
    # float in the JSON register can differ in its last place across LAPACKs.
    number = r'(?<![\w.])(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![\w.])'
    a, b = re.split(number,stored), re.split(number,fresh)
    if len(a) == len(b):
        for i,(old,new) in enumerate(zip(a,b,strict=True)):
            if old == new:
                continue
            if i%2 and any(ch in old+new for ch in '.eE') and abs(float(old)-float(new))<=2e-7:
                continue
            context = ''.join(b[max(0,i-12):i])[-140:]
            raise ValueError(f'{path.name} near {context!r}: stored {old[:160]!r}, built {new[:160]!r}')
        return
    i = next((n for n,(old,new) in enumerate(zip(a,b)) if old!=new),min(len(a),len(b)))
    raise ValueError(f'{path.name} register tokens differ near {"".join(b[max(0,i-12):i+4])[-180:]!r}')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--check',action='store_true',help='report out-of-date outputs')
    mode.add_argument('--refit',action='store_true',help='solve and store new flat corner positions after a seam change')
    args=parser.parse_args()
    for path,output in regenerated(args.refit).items():
        if args.check:
            verify_projection(path,output)
        else:
            path.write_bytes(output)
