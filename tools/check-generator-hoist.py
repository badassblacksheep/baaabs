"""Check the fitted suspended frame and refresh its preliminary static-load table."""
import argparse
import json
from pathlib import Path
import runpy

import numpy as np

from body_workshop import surfaces, world_meshes
from generator_hoist import DESIGN, STUDY
from survey_deck import mesh_bounds
from survey_fit import ROOT

CLEARANCE = runpy.run_path(str(ROOT/'tools/check-panel-clearance.py'))['penetrations']


def analyze(data, dx=0., dz=0., lift=False):
    """Simply supported crossheads with restrained uplift and an outboard overhang.

    Reactions are forces applied by each bearer to its crosshead (positive upward).
    X is longitudinal and Z increases from the curb side toward the driver side.
    """
    g = DESIGN['gravityMS2']
    x0, x1 = data['end_x_m']
    outer, inner = data['hanger_z_m']
    near, far = data['bearer_z_m']
    left, right = data['beam_tip_z_m']
    gx, _, gz = data['housing_center_m']
    members = data['members']
    tray = [m for m in members if m['section']=='tray']
    hoisted = [(m['mass_kg'], *np.array(m['center_m'])[[0,2]]) for m in tray]
    hoisted.extend([(data['generator_mass_kg'], gx+dx, gz+dz), (DESIGN['movableHardwareAllowanceKg'],gx,gz)])
    fixed = [m for m in members if m['section'] not in ('tray','crosshead')]
    beam_mass = next(m['mass_kg'] for m in members if m['role']=='crosshead')
    fixed_hardware = DESIGN['hardwareAllowanceKg']-DESIGN['movableHardwareAllowanceKg']
    ws = beam_mass*g/(right-left)
    mult = DESIGN['hoistLoadMultiplier'] if lift else 1.
    beam_h, beam_w, t = np.array(DESIGN['sectionsMM']['crosshead'])/1000
    inertia = (beam_w*beam_h**3-(beam_w-2*t)*(beam_h-2*t)**3)/12
    per_end = []
    for end in range(2):
        def share(x):
            f = (x-x0)/(x1-x0)
            return (1-f, f)[end]
        hloads = np.zeros(2)
        for mass, x, z in hoisted:
            outer_fraction = (inner-z)/(inner-outer)
            if not 0 <= outer_fraction <= 1:
                raise ValueError('Tray load lies outside the assumed lateral support pair')
            hloads += mass*g*share(x)*mult*np.array([outer_fraction,1-outer_fraction])
        hook = sum(hloads) if lift else 0.
        loads = [(hook,gz)] if lift else list(zip(hloads,(outer,inner)))
        loads.extend((m['mass_kg']*g*share(m['center_m'][0]),m['center_m'][2]) for m in fixed)
        loads.append((fixed_hardware*g/2,outer))
        total = sum(p for p,z in loads)+beam_mass*g
        moment = sum(p*(z-near) for p,z in loads)+beam_mass*g*((left+right)/2-near)
        rfar = moment/(far-near)
        rnear = total-rfar
        if not np.isclose(rfar*(far-near),moment) or not np.isclose(rnear+rfar,total):
            raise ValueError('Crosshead reactions do not balance')
        # Continuous UDL + discrete forces; extrema of M occur at a load or zero shear.
        forces = [(rnear,near),(rfar,far)]+[(-p,z) for p,z in loads]
        breaks = sorted({left,right,*(z for f,z in forces)})
        points = breaks.copy()
        for a,b in zip(breaks,breaks[1:]):
            root = left+sum(f for f,z in forces if z<=a)/ws
            if a<root<b:
                points.append(root)
        moments = [sum(f*max(0,v-z) for f,z in forces)-ws*(v-left)**2/2 for v in points]
        if abs(moments[breaks.index(right)])>1e-7:
            raise ValueError('Free end did not close to zero moment')
        peak_moment = max(map(abs,moments))
        per_end.append(dict(near=rnear,uplift=max(0.,-rfar),moment=peak_moment,
                            stress=peak_moment*(beam_h/2)/inertia,
                            pin=0. if lift else max(hloads), end_load=sum(hloads), hook=hook))
    return {key:max(v[key] for v in per_end) for key in per_end[0]}


def verify_geometry(model):
    data = model.doc['scenes'][model.doc.get('scene',0)]['extras']['generator_hoist']
    meshes = list(world_meshes(model))
    rack = [(n,w) for n,w in meshes if n.get('extras',{}).get('hoist_role')]
    roles = [n['extras']['hoist_role'] for n,w in rack]
    assert [roles.count(k) for k in ('drop','park_pin','housing_support','lift_line','hoist_block','crosshead','seat')] == [4,4,2,2,2,2,4]
    assert all(n['extras']['road_retained'] is False for n,w in rack)
    assert all(model.doc['materials'][p['material']]['name'].startswith('Workshop_equipment_')
               for n,w in rack for p in model.doc['meshes'][n['mesh']]['primitives'])
    assert all(n.get('extras',{}).get('hoist_role') or n.get('extras',{}).get('component')!='gen_mount' for n,w in meshes)
    housing = next(mesh_bounds(model,n,w) for n,w in meshes if n['name']==DESIGN['referenceNode'])
    feet = [mesh_bounds(model,n,w) for n,w in rack if n['extras']['hoist_role']=='housing_support']
    assert all(abs(b[1,1]-housing[0,1])<1e-5 for b in feet)
    wall = min(mesh_bounds(model,n,w)[0,2] for n,w in meshes if n['name'].startswith('Bus__Curb lower skin '))
    lower = [mesh_bounds(model,n,w) for n,w in rack if n['extras']['hoist_role'] in
             ('drop','brace','tray_end','tray_rail','housing_support','lift_lug','lock_lug','park_pin')]
    setback = wall - max(b[1,2] for b in lower)
    assert setback > 0
    # Check fixed deck, deployed wing slides and pins, donor skins, generator and exhaust.
    others = []
    for n,w in meshes:
        meta = n.get('extras',{})
        if meta.get('floor_pose')=='folded' or meta.get('hoist_role'):
            continue
        if n['name'].startswith('Bus__') or meta.get('floor_role') or meta.get('component') in ('exhaust','generator'):
            tris = np.concatenate([a for _,a in surfaces(model,n,w)])
            valid = np.linalg.norm(np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0]),axis=1)>1e-10
            tris=tris[valid]
            if len(tris):
                others.append((n['name'],tris,tris.min(1),tris.max(1)))
    assert roles.count('receiver_pin') == 4
    for n,w in rack:
        if n['extras']['hoist_role']=='receiver_pin':
            pin = mesh_bounds(model,n,w)
            bearings = [mesh_bounds(model,b,bw) for b,bw in meshes if b.get('extras',{}).get('floor_role')=='Continuous side bearer']
            assert sum(pin[0,2]<b[0,2]<b[1,2]<pin[1,2] and b[0,1]<pin[0,1]<pin[1,1]<b[1,1] for b in bearings)==1
        triangles = np.concatenate([tri for _,tri in surfaces(model,n,w)])
        low, high = triangles.min((0,1)),triangles.max((0,1))
        for name,tris,lo,hi in others:
            if name=='Continuous side bearer | fixed' and n['extras']['hoist_role']=='receiver_pin':
                continue  # Deliberate double-shear web pickup, checked above.
            if np.any(hi.max(0)<low+1e-6) or np.any(lo.min(0)>high-1e-6):
                continue
            for a in triangles:
                mask = np.all(hi>=a.min(0)-1e-6,axis=1)&np.all(lo<=a.max(0)+1e-6,axis=1)
                if mask.any() and CLEARANCE(a,tris[mask],triangles,lambda j:tris).any():
                    raise ValueError(n['name']+' intersects '+name)
    return data,setback


def report(data,setback):
    nominal = analyze(data)
    d = DESIGN['cgSensitivityM']
    offset = [analyze(data,dx,dz) for dx in (-d,d) for dz in (-d,d)]
    lift = [analyze(data,dx,0,lift=True) for dx in (-d,d)]
    peak = lambda cases:{k:max(c[k] for c in cases) for k in cases[0]}
    table = []
    for label,c,role in [('Parked, centered',nominal,'pin'),('Parked, offset CG',peak(offset),'pin'),('Installation lift',peak(lift),'hook')]:
        table.append('<tr><th scope="row">'+label+'</th>'+''.join(f'<td>{c[key]/1000:.2f}</td>' for key in ('near','uplift','moment'))+
                     f'<td>{c["stress"]/1e6:.1f}</td><td>{c[role]/1000:.2f} {"per hook" if role=="hook" else "per pin"}</td></tr>')
    mass = sum(m['mass_kg'] for m in data['members'])
    tray = sum(m['mass_kg'] for m in data['members'] if m['section']=='tray')+DESIGN['movableHardwareAllowanceKg']
    weight = data['generator_mass_kg']*DESIGN['gravityMS2']/1000
    return f'''<p>The geometry contains {mass:.1f} kg of trial steel tube. With {DESIGN['hardwareAllowanceKg']} kg provisionally allocated to hoists, fittings, pins and seats, the reference generator and frame impose {(data['generator_mass_kg']+mass+DESIGN['hardwareAllowanceKg'])*DESIGN['gravityMS2']/1000:.2f} kN of parked gravity load on the fixed deck. The moving tray and its fittings account for {tray:.1f} kg. The lower frame clears the modeled closed curb-side body plane by {setback*1000:.0f} mm.</p>
<div class="scroll"><table><thead><tr><th>Case</th><th>Curb bearer downward (kN)</th><th>Opposite bearer uplift (kN)</th><th>Crosshead moment (kN·m)</th><th>Elastic bending (MPa)</th><th>Tray reaction (kN)</th></tr></thead><tbody>
{chr(10).join(table)}
</tbody></table></div>
<p>If one tray lock carries its entire end, its parked vertical demand reaches {peak(offset)['end_load']/1000:.2f} kN. The manufacturer’s restraint envelope for the 348 kg genset alone corresponds to {weight*DESIGN['manufacturerRestraintG']['vertical']:.2f} kN vertical in either direction and {weight*DESIGN['manufacturerRestraintG']['horizontal']:.2f} kN along either horizontal axis. These base-restraint forces require separate load combinations, connection and vehicle checks.</p>'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',type=Path)
    parser.add_argument('--check',action='store_true',help='Compare the public table with the active GLB')
    args = parser.parse_args()
    model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](args.model)
    data,setback = verify_geometry(model)
    block = report(data,setback)
    page = STUDY/'index.html'
    source = page.read_text()
    before,after = source.split('<!-- load-table -->')
    _,tail = after.split('<!-- /load-table -->')
    out = before+'<!-- load-table -->\n'+block+'\n<!-- /load-table -->'+tail
    if args.check and source != out:
        raise SystemExit('Published generator-hoist results differ from this release')
    if not args.check:
        page.write_text(out)
    print(f'Generator frame verified: {len(data["members"])} structural members, {setback*1000:.0f} mm minimum lateral setback.')
