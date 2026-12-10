"""Unconnected exterior reference shapes for the FE–02 public parts display."""
import numpy as np

from dj_booth import add_material, block
from earl_cabin_furniture import circular, in_frame, solid
from earl_entry_door import tube
from earl_event_fit import display_mesh


def profile(stations, count=40):
    return solid([circular(radius, height, count) for height, radius in stations])


def build(model):
    # These are separate exhibit objects, in display units. There is no
    # manufacturer's geometry or mating interface associated with these shapes.
    rubber = add_material(model, 'Hose jacket', [.034,.041,.055,1], .69)
    brass = add_material(model, 'Brass finish', [.72,.40,.10,1], .30,.67)
    alloy = add_material(model, 'Cast alloy', [.43,.48,.54,1], .38,.50)
    blue = add_material(model, 'Regulator cover', [.13,.28,.37,1], .37,.35)
    resin = add_material(model, 'Solenoid casing', [.047,.055,.068,1], .43)
    marks = {}
    def exhibit(key, label, x, batches):
        translated = [([np.asarray(f)+[x,0,0] for f in faces], mat) for faces,mat in batches]
        display_mesh(model,label,translated,display_only=True)
        bounds = np.asarray([v for faces,_ in translated for face in faces for v in face])
        marks[key] = ((bounds.min(axis=0) + bounds.max(axis=0)) / 2).tolist()

    def upright(faces):
        return in_frame(faces,[0,0,0],[1,0,0],[0,0,-1])

    # Domed cover, cast lower housing and a raised cover seam.
    housing = upright(profile([(0,.068),(.033,.083),(.079,.095),(.112,.13),(.138,.134)]))
    cover = upright(profile([(.138,.137),(.15,.138),(.157,.122),(.184,.104),
                             (.201,.070),(.211,.045),(.236,.043)]))
    exhibit('regulator','Regulator exterior',-.87,[(housing,alloy),(cover,blue)])

    # Render the ribbed ends as a visual texture, without a mating thread.
    rib = [(-.18,.042)]
    for offset in (-.175,-.15,-.125,-.10,-.075):
        rib += [(offset,.046),(offset+.009,.05),(offset+.018,.046)]
    ends = profile(rib) + profile([(-d,r) for d,r in reversed(rib)])
    flat = profile([(-.056,.053),(-.043,.063),(.043,.063),(.056,.053)],6)
    nipple = in_frame(ends+flat,[0,.069,0],[0,0,1],[0,-1,0])
    exhibit('nipple','Brass nipple exterior',-.29,[(nipple,brass)])

    # Closed coil casing with its molded connector; a generic visual reference.
    body = upright(profile([(0,.059),(.012,.083),(.042,.088),(.072,.061)],8))
    casing = block(-.069,.069,.065,.20,-.066,.066) + block(.065,.115,.107,.178,-.040,.04)
    fastener = upright(profile([(.20,.037),(.215,.042),(.23,.035)],6))
    exhibit('solenoid','Solenoid exterior',.29,[(body+fastener,brass),(casing,resin)])

    # A loose coil on the display surface, independent of the vehicle.
    angle = np.linspace(-.75, 3.8*np.pi, 80)
    path = np.column_stack((.145*np.cos(angle),.022+.05*np.linspace(0,1,len(angle)),
                            .113*np.sin(angle)))
    path = np.vstack((path[0]+[-.055,0,-.085],path,path[-1]+[.067,0,.08]))
    exhibit('hose','Loose LP hose',.87,[(tube(path,.014),rubber)])
    model.doc['scenes'][0]['extras']['labels'] = marks
