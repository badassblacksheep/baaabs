#!/usr/bin/env python3
"""Regenerate the parked vertical-load study with Python 3 and Node (floor recipe).

python3 tools/study-corner-angles.py [--baseline-glb PATH] [--check]
All coordinates in the analysis are inches aft of the front bumper and inches
toward the driver from vehicle center. Positive P is a downward applied load.
"""

import argparse
import csv
import hashlib
import json
import math
import struct
import subprocess
import sys
import runpy
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DEST = SITE / "structural/corner-15/load-study.json"
MODEL_NAME = "baaabs-earl-iteration14.glb"
INCH = 0.0254
KG_PER_LB = 0.45359237
ASSUMED_YIELD_KSI = 36.0
ENDS = ("front", "rear")
SIDES = ("driver", "passenger")
CORNERS = tuple(f"{end}-{side}" for end in ENDS for side in SIDES)


def read(relative):
    return json.loads((SITE / relative).read_text())


def close(actual, expected):
    if not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-6):
        raise ValueError(f"Equilibrium or reference check failed: {actual} vs {expected}")


def baseline(path):
    with path.open("rb") as f:
        magic, version, _size, length, kind = struct.unpack("<4sIII4s", f.read(20))
        if (magic, version, kind) != (b"glTF", 2, b"JSON"):
            raise ValueError("Expected a glTF 2 binary assembly")
        chunk = f.read(length)
        doc = json.loads(chunk)
    scene = doc["scenes"][doc.get("scene", 0)]
    pending = list(scene["nodes"])
    nodes = []
    while pending:
        n = doc["nodes"][pending.pop()]
        nodes.append(n)
        pending.extend(n.get("children", []))
    return scene["extras"], nodes, bumper_radii(doc), hashlib.sha256(chunk).hexdigest()


def floor_weight():
    # Use the extended aft leaves and the mass ledger that owns the floor geometry.
    js = """
import {readFileSync} from 'node:fs';
import {foldingFloor} from './site/structural/floor-09/floor.mjs';
const base = new URL('./site/structural/modular-07/', import.meta.url);
const read = p => JSON.parse(readFileSync(new URL(p, base)));
const design = read('design.json');
const {candidate: frame, donor} = read(design.inputs.recipe);
const aft = read('../corners-12/design.json');
const original = read(new URL(aft.inherits, new URL('../../', base)));
const shape = {...original, ...aft, previousEndInsetBays: original.wingEndInsetBays};
const study = foldingFloor({design, frame, donor, material: read(design.inputs.material)},
    read(new URL(shape.baseline, new URL('../floor-09/', base))), shape);
console.log(JSON.stringify([study.deckedLb, study.fixedArea, study.wingArea,
                            study.wingPlyLb + study.wingFrameLb, study.layout.begin/0.0254]));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", js], cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True
    )
    return json.loads(result.stdout)


@dataclass(frozen=True)
class Load:
    p: float
    x: float
    z: float


def load_sources(scene, nodes, recipe):
    bumper = scene["survey_stations_world_x_m"][0]
    frame = recipe["candidate"]
    front, rear = [v / INCH for v in frame["deckBoundsM"]]
    middle = (front + rear) / 2
    total, fixed_area, wing_area, wing_lb, wing_from = floor_weight()
    # Rounded mass substitution from the published, geometry-integrated saddle study.
    new_truss_lb, replaced_shore_lb = 653, 608
    deck = [
        Load(total - wing_lb + new_truss_lb - replaced_shore_lb, middle, 0),
        Load(wing_lb, (wing_from + rear) / 2, 0),
    ]
    extra = [Load(recipe["loadInputs"]["gearLbf"], middle, 0)]
    sound = [
        n["extras"]["reference_mass_kg"]
        for n in nodes
        if n.get("extras", {}).get("component") == "sound" and "reference_mass_kg" in n["extras"]
    ]
    if not sound:
        raise ValueError("Rev 14 scene contains no audio reference masses")
    rx, _, rz = scene["sub_rack"]["target_m"]
    extra.append(Load(sum(sound) / KG_PER_LB, (rx - bumper) / INCH, rz / INCH))
    hoist = scene["generator_hoist"]
    cfg = read("structural/generator-hoist/design.json")
    gx, _, gz = hoist["housing_center_m"]
    movable = cfg["movableHardwareAllowanceKg"]
    fixed = cfg["hardwareAllowanceKg"] - movable
    masses = [(m["mass_kg"], m["center_m"][0], m["center_m"][2]) for m in hoist["members"]]
    masses.extend(
        [
            (hoist["generator_mass_kg"] + movable, gx, gz),
            (fixed, sum(hoist["end_x_m"]) / 2, min(hoist["hanger_z_m"])),
        ]
    )
    generator = [Load(m / KG_PER_LB, (x - bumper) / INCH, z / INCH) for m, x, z in masses]
    extra.extend(generator)
    columns = {
        "bare": "Bare steel (lb)",
        "light": "With 0.5 lb/ft edging + 2 lb fittings (lb)",
        "heavy": "With 1 lb/ft edging + 2 lb fittings (lb)",
    }
    panels = {key: [] for key in columns}
    with (SITE / "assets/earl-dj-panel-register.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            if not row[columns["bare"]]:
                continue  # register also lists non-sheet items
            verts = json.loads(row["Vertices (world meters)"])

            # Authoring coordinates x aft, y passenger. Mid-extents approximate each CG.
            def mid(i):
                return (min(p[i] for p in verts) + max(p[i] for p in verts)) / 2

            for key, column in columns.items():
                panels[key].append(Load(float(row[column]), (mid(0) - bumper) / INCH, -mid(1) / INCH))
    return (
        deck,
        extra,
        panels,
        {
            "parkedDeckOnlyLbf": sum(q.p for q in deck),
            "floorRecipeLbf": total,
            "fixedAreaFt2": fixed_area,
            "wingAreaFt2": wing_area,
            "wingFrameAndPlywoodLbf": wing_lb,
            "wingStartsAftIn": wing_from,
            "priorFiveShorePairsLbfApprox": replaced_shore_lb,
            "seamTrussAndFeetLbfApprox": new_truss_lb,
            "parkedGeneratorHoistLbf": sum(q.p for q in generator),
            "audioReferenceLbf": sum(sound) / KG_PER_LB,
            "cabinetCount": len(sound),
            "gearLbf": recipe["loadInputs"]["gearLbf"],
            "sheetCount": len(panels["bare"]),
            "sheetAssemblyLbf": {name: sum(q.p for q in rows) for name, rows in panels.items()},
            "personInputs": {k: recipe["loadInputs"][k] for k in ("people", "personLbf", "liveMultiplier")},
            "historicalPanelAllowanceLbfForComparisonOnly": recipe["loadInputs"]["panelAllowanceLbf"],
            "floorBasis": "Rev 12 extended-wing ledger plus the rounded Rev 13 truss-for-shores mass change from structural/index.html and tools/check-seam-truss.py. Core and truss CG assumed at deck midpoint, wings at their footprint midpoint. The inherited portal weight is a proxy for changed end frames.",
            "skinBasis": "Each registered sheet is charged to the four-corner structure at its outline bounding-box center. Actual tributary attachments and panel CGs are unknown. Edging and fittings are two handling estimates.",
            "equipmentBasis": "Parked genset at model housing center, tube masses at member centers, hardware at the tray and outer hangers. Audio cabinet reference masses lumped at the rack target. The separate service-gear allowance is assumed centered.",
            "unweighed": "Corner steel mass change, wing mechanisms, guards and their hardware, audio cradle, head framing, electronics, unregistered fittings and installation tolerances. Weigh complete assemblies and locate their installed CGs.",
        },
    )


def corners_from_loads(loads, corners):
    """Two side load paths. Signed lever reactions permit overhangs on either axis."""
    result = dict.fromkeys(CORNERS, 0.0)
    for q in loads:
        aft = {}
        lateral = {}
        for side in SIDES:
            a, b = [corners[f"{end}-{side}"] for end in ENDS]
            aft[side] = (q.x - a["xIn"]) / (b["xIn"] - a["xIn"])
            lateral[side] = a["zIn"] + aft[side] * (b["zIn"] - a["zIn"])
        driver = (q.z - lateral["passenger"]) / (lateral["driver"] - lateral["passenger"])
        for side, share in zip(SIDES, (driver, 1 - driver)):
            result[f"front-{side}"] += q.p * share * (1 - aft[side])
            result[f"rear-{side}"] += q.p * share * aft[side]
    close(sum(result.values()), sum(q.p for q in loads))
    for field, coord in [("xIn", "x"), ("zIn", "z")]:
        close(
            sum(v * corners[k][field] for k, v in result.items()), sum(q.p * getattr(q, coord) for q in loads)
        )
    return result


def end_demand(end, reactions, geom):
    keys = [f"{end}-{side}" for side in SIDES]
    a, b = [geom["corners"][key] for key in keys]
    pd, pp = [reactions[key] for key in keys]
    span = geom["ends"][end]["railSpacingIn"]
    channel_x = geom["ends"][end]["channelXIn"]
    total = pd + pp
    roll = pd * a["zIn"] + pp * b["zIn"]
    rd, rp = total / 2 + roll / span, total / 2 - roll / span
    close(rd + rp, total)
    close((rd - rp) * span / 2, roll)
    arms = {}
    for side, point, force, zr in zip(SIDES, [a, b], [pd, pp], [span / 2, -span / 2]):
        # A root on one rail needs a moment path even if both rail seats stay compressed.
        arms[side] = {
            "rootShearLbf": force,
            "rootUpliftLbf": max(0.0, -force),
            "transverseOffsetIn": point["zIn"] - point["rootZIn"],
            "longitudinalOffsetIn": point["xIn"] - point["rootXIn"],
            "rollLbfFt": force * (point["zIn"] - point["rootZIn"]) / 12,
            "pitchLbfFt": force * (point["xIn"] - point["rootXIn"]) / 12,
            "oemOutreachRollLbfFt": force * (point["zIn"] - zr) / 12,
            "oemTransferPitchLbfFt": force * (point["xIn"] - channel_x) / 12,
        }
    # If a cross-tie takes transverse moment at rail seats at different stations,
    # the transverse shear transfer itself introduces longitudinal moment.
    pitch = pd * (a["xIn"] - channel_x) + pp * (b["xIn"] - channel_x)
    stagger = pitch - rd * (a["rootXIn"] - channel_x) - rp * (b["rootXIn"] - channel_x)
    return {
        "oemCrossChannel": {
            "driverRailLbf": rd,
            "passengerRailLbf": rp,
            "maxHoldDownLbf": max(0.0, -rd, -rp),
            "pitchLbfFt": pitch / 12,
        },
        "independentArms": arms,
        "crossTieAtSplitRailStations": {
            "driverRailLbf": rd,
            "passengerRailLbf": rp,
            "residualPitchLbfFt": stagger / 12,
        },
    }


def angle_properties(b, t, h=None):
    """Gross sharp-corner angle. Local x runs along the longitudinal leg, y inboard."""
    h = b if h is None else h
    if not 0 < t < min(b, h):
        raise ValueError("Require positive dimensions with thickness below both leg widths")
    a = t * (h + b - t)
    cx = (t * b * b + (h - t) * t * t) / (2 * a)
    cy = (t * h * h + (b - t) * t * t) / (2 * a)
    ix = (t * h**3 + (b - t) * t**3) / 3 - a * cy**2
    iy = (t * b**3 + (h - t) * t**3) / 3 - a * cx**2
    ixy = t * t * (h * h + b * b - t * t) / 4 - a * cx * cy
    half_diff = math.hypot((ix - iy) / 2, ixy)
    weak, strong = (ix + iy) / 2 - half_diff, (ix + iy) / 2 + half_diff
    theta = math.atan2(-2 * ixy, ix - iy) / 2
    return {
        "legIn": b,
        "endFaceLegIn": h,
        "thicknessIn": t,
        "areaIn2": a,
        "centroidLocalIn": [cx, cy],
        "IxIn4": ix,
        "IyIn4": iy,
        "IxyIn4": ixy,
        "IweakIn4": weak,
        "IstrongIn4": strong,
        "rWeakIn": math.sqrt(weak / a),
        "weakBendingStressCoordinateDeg": math.degrees(theta),
        "bOverT": max(b, h) / t,
    }


def eccentric_stress(section, p, pe_weak, pe_strong, magnify):
    """One-leg group line at the long-leg midpoint and half-thickness."""
    cx, cy = section["centroidLocalIn"]
    ex, ey = section["legIn"] / 2 - cx, section["thicknessIn"] / 2 - cy
    fu = 1 / (1 - p / pe_weak) if magnify else 1.0
    fv = 1 / (1 - p / pe_strong) if magnify else 1.0
    return fiber_stress(section, p, ex, ey, fu, fv)


def fiber_stress(section, p, ex, ey, fu=1.0, fv=1.0):
    b, h, t = (section[k] for k in ("legIn", "endFaceLegIn", "thicknessIn"))
    cx, cy = section["centroidLocalIn"]
    theta = math.radians(section["weakBendingStressCoordinateDeg"])
    co, si = math.cos(theta), math.sin(theta)
    eu, ev = co * ex + si * ey, -si * ex + co * ey
    stresses = []
    for x, y in [(0, 0), (b, 0), (b, t), (t, t), (t, h), (0, h)]:
        u = co * (x - cx) + si * (y - cy)
        v = -si * (x - cx) + co * (y - cy)
        stresses.append(
            p / section["areaIn2"]
            + p * (fu * eu * u / section["IweakIn4"] + fv * ev * v / section["IstrongIn4"])
        )
    return max(map(abs, stresses)) / 1000


def angle_screen(geom, cases, e_psi, trial):
    rows = []
    for b, t in sorted({(2.0, 0.25), (3.0, 0.25), (4.0, 0.25), (4.0, 0.375), trial}):
        props = angle_properties(b, t)
        slender_limit = 0.45 * math.sqrt(e_psi / (ASSUMED_YIELD_KSI * 1000))
        props["assumedYieldKsi"] = ASSUMED_YIELD_KSI
        props["axialLegSlenderLimit"] = slender_limit
        props["slenderLegAtAssumedYield"] = props["bOverT"] > slender_limit
        by_corner = {}
        for key in CORNERS:
            governing = max(cases, key=lambda c: c["cornerLbf"][key])
            p = governing["cornerLbf"][key]
            length = geom["corners"][key]["unbracedIn"]
            eccentricity = math.hypot(
                b / 2 - props["centroidLocalIn"][0], t / 2 - props["centroidLocalIn"][0]
            )
            studies = []
            for k, segment in [(1.0, length), (2.0, length), (1.0, length / 2)]:
                le = k * segment
                weak, strong = [math.pi**2 * e_psi * props[i] / le**2 for i in ("IweakIn4", "IstrongIn4")]
                studies.append(
                    {
                        "K": k,
                        "segmentIn": segment,
                        "KLoverRmin": le / props["rWeakIn"],
                        "eulerWeakLbf": weak,
                        "PoverEulerWeak": p / weak,
                        "amplifiedElasticStressKsi": eccentric_stress(props, p, weak, strong, True)
                        if p < weak
                        else None,
                    }
                )
            by_corner[key] = {
                "loadCase": governing["id"],
                "compressionLbf": p,
                "oneLegEccentricityIn": eccentricity,
                "jointMomentLbfIn": p * eccentricity,
                "centeredGrossStressKsi": p / props["areaIn2"] / 1000,
                "firstOrderPeakFiberKsi": eccentric_stress(props, p, 0, 0, False),
                "stability": studies,
            }
        rows.append({"section": props, "corners": by_corner})
    return rows


def geometry(scene, nodes, survey, cfg, bumper_radii):
    steel = cfg["section"]
    bumper = scene["survey_stations_world_x_m"][0]
    length = (scene["survey_stations_world_x_m"][-1] - bumper) / INCH
    rails = survey["inferences"]["chassis_rail_geometry"]
    body = read("survey-results/underbody.json")["undercarriage"]
    bearer = next(n for n in nodes if n.get("extras", {}).get("floor_role") == "Continuous side bearer")
    mat = bearer["matrix"]
    beam_bottom = (mat[13] - abs(mat[9]) / 2) / INCH
    height = beam_bottom - steel["upperSeatThicknessIn"] - cfg["lower"]["outriggerTopIn"]
    ends, corners = {}, {}
    for end, sign_x, origin in [("front", 1, 0), ("rear", -1, length)]:
        spec = cfg[end]
        # OEM transverse connection faces in earl_undercarriage.py. The new web
        # plates may occupy a different face; keep the two offsets independent.
        oem_web = rails[end]["outside_width" if end == "front" else "inside_width"] / 2
        ends[end] = {
            "railSpacingIn": 2 * oem_web,
            "envelopeMidpointSpacingIn": rails[end]["geometric_centerline_spacing"],
            "channelXIn": origin + sign_x * body[end]["centerInsetIn"],
            "channelHalfSpanIn": rails[end]["outside_width"] / 2 + body[end]["beyondRailsIn"],
            "bumperHalfWidthIn": bumper_radii[end],
        }
        for side, sign_z in [("driver", 1), ("passenger", -1)]:
            section = angle_properties(spec["longitudinalLegIn"], steel["thicknessIn"], spec["endFaceLegIn"])
            cx, cy = section["centroidLocalIn"]
            z_heel = bumper_radii[end] + spec["outerHeelBeyondBumperSideIn"]
            # _corner() places the upper plate across the bearer and the post.
            # Assume contact resultant at the middle of the actual bearer footprint.
            z_bearer = abs(mat[14]) / INCH
            # The rear web opens outward. _web_face targets the outer face of
            # its web, one modeled web thickness beyond the inner envelope.
            root_radius = oem_web + (rails["web_thickness"] if end == "rear" else 0.0)
            ends[end]["modeledSection"] = section
            corners[f"{end}-{side}"] = {
                "xIn": origin + sign_x * (spec["heelInsetIn"] + spec["longitudinalLegIn"] / 2),
                "zIn": sign_z * z_bearer,
                "postXIn": origin + sign_x * (spec["heelInsetIn"] + cx),
                "postZIn": sign_z * (z_heel - cy),
                "seatMinusPostCentroidLocalIn": [spec["longitudinalLegIn"] / 2 - cx, z_heel - cy - z_bearer],
                "rootXIn": origin + sign_x * spec["webCenterInsetIn"],
                "rootZIn": sign_z * root_radius,
                "unbracedIn": height,
            }
    return {
        "corners": corners,
        "ends": ends,
        "bumperToBumperModelIn": length,
        "coordinateBasis": "Inches from front bumper (+aft), centerline (+driver). xIn,zIn locate the upper seat load at the modeled bearer centerline and mid-length of the top plate. postXIn,postZIn locate the angle centroid. rootXIn,rootZIn locate the independent web face. Heel offsets, leg orientation and modeled web faces follow tools/corner_angles15.py. Actual contact resultants, web thickness and restraints require measurement.",
        "unbracedBasis": "Initially use entire rise between lower arm top and upper seat. The half-length example requires a positive two-axis brace with a load path. Roof skin and mirror offsets provide zero effective bracing.",
        "roof": {
            "modelStationsFromRoofEdgeIn": scene["roof_stations_in"],
            "modelRoofEdgeAftOfBumperIn": (scene["roof_front_world_x_m"] - bumper) / INCH,
            "roofEdgeDatum": survey["inferences"]["roof_seam_layout"]["datum"],
            "closureResidualIn": survey["inferences"]["roof_seam_layout"]["closure_residual"],
            "saddleConfig": read("structural/seam-truss/design.json"),
            "assumedSaddleVerticalLbf": 0,
            "fieldEvidenceNeeded": "Verify each of sixteen footprint profiles, rivet relief, seam-to-full-bow offsets, plate contact, loss of contact under twist, body mount path and stiffness. A verified compression-only saddle could redistribute load. Zero reaction here is a boundary condition, not a bound for every member.",
        },
        "railBasis": rails["profile"],
        "rearClosure": rails["rear"]["derived_notes"],
        "observedChannelEvidence": body["evidence"],
        "channelFitOnly": {end: body[end] for end in ENDS},
        "railFieldReadings": [v for v in survey["measurements"] if v["id"].startswith("CH-")],
        "channelCapacityEvidence": "A modeled 0.28 in wall or visible tow hardware supplies no verified vertical bending, web-bearing, uplift or fatigue resistance. Channel wall, end plates, flange/web transitions, material and remaining thickness require direct measurement and OEM review.",
    }


def compare_cases(geom, recipe, deck, extras, panels):
    frame = recipe["candidate"]
    lo, hi = [x / INCH for x in frame["deckBoundsM"]]
    half = frame["deckWidthIn"] / 2
    reach = read("structural/floor-09/design.json")["wingProjectionIn"]
    patch = read("structural/modular-07/design.json")["stiffnessStudy"]["crowdPatchFt"] * 12
    person = recipe["loadInputs"]["personLbf"]
    n = recipe["loadInputs"]["people"]
    alpha = recipe["loadInputs"]["liveMultiplier"]
    cases = []

    def add(label, loads, description):
        r = corners_from_loads(loads, geom["corners"])
        cases.append(
            {
                "id": label,
                "description": description,
                "totalDownLbf": sum(p.p for p in loads),
                "cornerLbf": r,
                "ends": {end: end_demand(end, r, geom) for end in ENDS},
            }
        )

    add(
        "deck-dead",
        deck,
        "Installed dancefloor alone, parked, wings deployed. The steel and plywood ledger includes its provisional corner support weight proxy.",
    )
    for factor in (1, alpha):
        add(
            f"deck-balanced-{factor:g}x",
            deck + [Load(n * person * factor, (lo + hi) / 2, 0)],
            "Installed dancefloor plus the project crowd spread over the fixed rectangle; sheep, genset, audio and service equipment excluded.",
        )
        for end, x in [("front", lo + patch / 2), ("rear", hi - patch / 2)]:
            for side, sign in [("driver", 1), ("passenger", -1)]:
                z = sign * (half / 2 if end == "front" else half + reach / 2)
                add(
                    f"deck-crowd-{end}-{side}-{factor:g}x",
                    deck + [Load(n * person * factor, x, z)],
                    "Installed deck plus the full target crowd in a 12 ft longitudinal end strip, half the core width at front or one deployed rear wing.",
                )
    for end, x in [("front", lo), ("rear", hi)]:
        for side, sign in [("driver", 1), ("passenger", -1)]:
            z = sign * (half if end == "front" else half + reach)
            add(
                f"deck-one-person-{end}-{side}",
                deck + [Load(person * alpha, x, z)],
                "Installed dancefloor plus one amplified person at a floor corner; wings deployed.",
            )
    dead = deck + extras
    for end in ENDS:
        # FBD of the hardware: a force directly on the candidate post.
        for side in SIDES:
            key = f"{end}-{side}"
            corner = geom["corners"][key]
            add(
                "one-person-post-" + key,
                [Load(person * alpha, corner["xIn"], corner["zIn"])],
                "One amplified person directly at this post. Increment only.",
            )
    light = dead + panels["light"]
    for key in ("bare", "light", "heavy"):
        add("dead-" + key, dead + panels[key], "Parked assembly with this panel mass basis.")
    add(
        "balanced-static",
        light + [Load(n * person, (lo + hi) / 2, 0)],
        "Light-edged dead load plus the unamplified crowd centered on the fixed deck.",
    )
    add(
        "balanced-live",
        light + [Load(n * person * alpha, (lo + hi) / 2, 0)],
        "Light-edged dead load plus amplified crowd centered on the fixed deck.",
    )
    for end, x in [("front", lo), ("rear", hi)]:
        for side, s in [("driver", 1), ("passenger", -1)]:
            width = half if end == "front" else half + reach
            add(
                "weighted-one-person-" + end + "-" + side,
                light + [Load(person * alpha, x, s * width)],
                "Light-edged dead load plus one amplified person at the extreme floor corner, rear wings deployed.",
            )
            xc = (lo + patch / 2) if end == "front" else (hi - patch / 2)
            zc = s * (half / 2 if end == "front" else half + reach / 2)
            add(
                "crowd-" + end + "-" + side,
                light + [Load(n * person * alpha, xc, zc)],
                "Light-edged dead plus full amplified crowd in a 12 ft end strip. Front uses one fixed-deck half. Rear uses one wing. Extreme concentration sensitivity; no occupancy inference.",
            )
    # Repeat the more demanding combined dead/live assumptions on both sides and ends.
    for end, x in [("front", lo + patch / 2), ("rear", hi - patch / 2)]:
        for side, s in [("driver", 1), ("passenger", -1)]:
            z = s * (half / 2 if end == "front" else half + reach / 2)
            add(
                "heavy-3x-" + end + "-" + side,
                dead + panels["heavy"] + [Load(n * person * 3, x, z)],
                "Heavy edging plus 3x crowd sensitivity on the same end strip.",
            )
    return cases


def bypass_check(spec, section, cases):
    """Assume the upper seat force is centered on the main straight section."""
    b = spec["longitudinalLegIn"]
    close(b, spec["endFaceLegIn"])
    small = angle_properties(b, section["thicknessIn"])
    full = angle_properties(section["longitudinalLegIn"], section["thicknessIn"])
    delta = full["centroidLocalIn"][0] - small["centroidLocalIn"][0]
    # Axes following the actual legs at the front: +aft and +inboard.
    # Reduced heel steps forward and inboard; upper centroid stays on original line.
    ex = spec["forwardStepIn"] + delta
    ey = -spec["inboardStepIn"] + delta
    unit = fiber_stress(small, 1000.0, ex, ey)
    rows = []
    for case in cases:
        if case["id"] in ("deck-dead", "deck-balanced-2x", "dead-light") or case["id"].startswith(
            ("deck-crowd-front", "crowd-front", "heavy-3x-front")
        ):
            for side in SIDES:
                p = case["cornerLbf"]["front-" + side]
                rows.append(
                    {
                        "case": case["id"],
                        "side": side,
                        "compressionLbf": p,
                        "resultantBendingLbfIn": p * math.hypot(ex, ey),
                        "elasticPeakFiberKsi": unit * p / 1000,
                    }
                )
    worst = max(rows, key=lambda r: r["elasticPeakFiberKsi"])
    return {
        "section": small,
        "stepGeometry": spec,
        "upperLineMinusReducedCentroidLocalIn": [ex, ey],
        "at1000Lbf": {"resultantMomentLbfIn": 1000 * math.hypot(ex, ey), "peakFiberKsi": unit},
        "rows": rows,
        "assumedYieldKsi": ASSUMED_YIELD_KSI,
        "result": (
            "Nonviable as an unbraced gravity path in this geometry. First-order elastic demand exceeds assumed yield."
            if worst["elasticPeakFiberKsi"] > ASSUMED_YIELD_KSI
            else "Gross first-order yield threshold unexceeded in these cases."
        ),
        "interpretation": "Assumes the narrowed segment transfers the full upper load along its original vertical line. Gross elastic stress above yield signals failure of that idealization; extrapolated values are demand indicators. Transition slopes, joints, local buckling and second-order response require separate checks.",
        "straightAlternative": "A continuous full section on one centroid line eliminates the mirror step P*e. A displaced seat or bent lower return still needs a force couple and lateral restraint.",
    }


def bumper_radii(doc):
    # Rev 14 donor and its bumpers have identity rotation and scale. Their
    # mesh extent supplies the transverse envelope for the Rev 15 heel datum.
    (donor,) = [n for n in doc["nodes"] if n.get("name") == "DONOR_BUS"]
    radii = {}
    for end in ENDS:
        (n,) = [
            doc["nodes"][i]
            for i in donor["children"]
            if doc["nodes"][i].get("name") == f"Bus__{end.title()} bumper"
        ]
        if any(k in n or k in donor for k in ("rotation", "scale", "matrix")) or donor.get("translation"):
            raise ValueError("Unexpected donor bumper transform")
        offset = n["translation"][2]
        zs = [
            doc["accessors"][p["attributes"]["POSITION"]][key][2] + offset
            for p in doc["meshes"][n["mesh"]]["primitives"]
            for key in ("min", "max")
        ]
        close(max(zs), -min(zs))
        radii[end] = max(zs) / INCH
    return radii


def actual_post_demands(geom, cases, e):
    result = {}
    for key in CORNERS:
        end, _side = key.split("-")
        s = geom["ends"][end]["modeledSection"]
        pt = geom["corners"][key]
        ex, ey = pt["seatMinusPostCentroidLocalIn"]
        pe = math.pi**2 * e * s["IweakIn4"] / pt["unbracedIn"] ** 2
        ps = pe * s["IstrongIn4"] / s["IweakIn4"]
        rows = {}
        for name in [
            "deck-dead",
            "deck-balanced-1x",
            "deck-balanced-2x",
            "deck-crowd-" + key + "-2x",
            "dead-light",
            "crowd-" + key,
        ]:
            case = next(c for c in cases if c["id"] == name)
            force = case["cornerLbf"][key]
            rows[name] = dict(
                axialLbf=force,
                seatMomentLbfIn=force * math.hypot(ex, ey),
                firstOrderPeakKsi=fiber_stress(s, force, ex, ey),
                PoverEulerWeak=force / pe,
                estimatedAmplifiedPeakKsi=fiber_stress(
                    s, force, ex, ey, 1 / (1 - force / pe), 1 / (1 - force / ps)
                )
                if force < pe
                else None,
            )
        result[key] = {
            "section": s,
            "centroidToSeatLocalIn": [ex, ey],
            "eulerWeakAtK1Lbf": pe,
            "eulerWeakAtK2Lbf": pe / 4,
            "loadCases": rows,
            "status": "Straight prismatic member sensitivity under the modeled bearer resultant. A separate seat/tie that recenters the load must develop this P*e couple elsewhere.",
        }
    return result


def mirror_templates(source):
    """Reuse the geometry team's body-corner coupons on the immutable donor."""
    import numpy as np

    audit = runpy.run_path(str(ROOT / "tools/check-corner-road.py"))
    parts = audit["load_scene"](source)[0]
    result = {}
    for side, number in [("driver", -1), ("passenger", 1)]:
        (arm,) = [p for p in parts if p.name == f"Bus__Mirror {number} arm"]
        cap = arm.tris[:12].reshape(-1, 3)
        xyz, counts = np.unique(cap.round(6), axis=0, return_counts=True)
        if len(xyz) != 13 or counts.max() != 12:
            raise ValueError(f"Unexpected fixed boot contact at {arm.name}")
        root = xyz[counts.argmax()]
        fit = audit["header_templates"](parts, arm, root, audit["bounds"](xyz), -number)
        result[side] = {
            "bodyCornerAftOfBumperIn": fit["header_aft_of_bumper"],
            "capFrontEdgeAftOfBodyIn": fit["cap_edge_aft_of_header"],
            "capFrontEdgeAftOfBumperIn": fit["cap_edge_aft_of_bumper"],
            "rootCenterAftOfBodyIn": fit["root_center_aft_of_header"],
            "templateResults": [
                {
                    "legIn": v["leg"],
                    "capLongitudinalResidualIn": v["cap_fore_aft_gap"],
                    "surfaces": v["regions"],
                    "otherDonorCrossings": v["donor_crossings"],
                }
                for v in fit["templates"]
            ],
        }
    return {
        "basis": "Original Rev 14 donor. At the vertical center of the contact cap, use the outermost point of the sliced front fascia on each side as the modeled body corner. Bumper nose is a separate X datum. Test 1 and 2 in leg templates of 1/4 in thickness over the contact-cap height band. Gaps are static mesh distances in inches.",
        "physicalObservation": "Owner reports 1–2 in at the physical body corner and a potentially farther-aft base. Endpoints, height and longitudinal registration await side-on field control.",
        "registration": "Photo fitting in tools/earl_mirrors.py constrains the housing and glass. It inherits the boot position from the donor and sweeps the elbow to the fitted neck. A protruding arm does not locate the fixed cap.",
        "status": "Physical mirror fit remains open. The front cap edge, boot envelope, arm path and both body and bumper datums need common-height registration on each side. Mirror adjustment, door sweep and sightlines affect usable clearance. These short coupon results give no structural restraint.",
        "source": "tools/check-corner-road.py header_templates, reference/donor-bus/2007-thomas-hdx/cockpit/mirrors.json",
        "sides": result,
    }


def run(glb):
    cfg = read("structural/corner-15/design.json")
    recipe = read("assets/earl-deck-model.json")
    survey = read("survey-results/measurements.json")
    scene, nodes, radii, digest = baseline(glb)
    geom = geometry(scene, nodes, survey, cfg, radii)
    deck, extras, panels, weights = load_sources(scene, nodes, recipe)
    cases = compare_cases(geom, recipe, deck, extras, panels)
    material = read("structural/iteration-06-materials.json")
    e = material["elasticModulusGPa"] * 1e9 / 6894.757293168
    trial = (cfg["rear"]["longitudinalLegIn"], cfg["section"]["thicknessIn"])
    angles = angle_screen(geom, cases, e, trial)
    deck_angles = angle_screen(geom, [c for c in cases if c["id"].startswith("deck-")], e, trial)
    installed = actual_post_demands(geom, cases, e)
    # Keep the rejected experiment reproducible if the active front becomes straight.
    bypass = cfg["front"].get("mirrorBypass")
    original = {
        "heightsIn": [88, 100, 112, 124],
        "forwardStepIn": 4.75,
        "inboardStepIn": 5.375,
        "longitudinalLegIn": 1.5,
        "endFaceLegIn": 1.5,
    }
    dogleg = bypass_check(bypass or original, {"longitudinalLegIn": 4.0, "thicknessIn": 0.25}, cases)
    dogleg["appliesTo"] = (
        "configured mirror bypass"
        if bypass
        else "Earlier rejected dogleg. Reference geometry used a 4 x 4 x 1/4 in main angle and a reduced 1.5 x 1.5 x 1/4 in middle. Per-force results are independent of the new geometry. Load-case examples apply current seat reactions to the old offset as a sensitivity."
    )
    one = next(c for c in cases if c["id"] == "one-person-post-front-driver")
    close(
        one["cornerLbf"]["front-driver"],
        recipe["loadInputs"]["personLbf"] * recipe["loadInputs"]["liveMultiplier"],
    )
    row = next(c for c in cases if c["id"] == "crowd-rear-driver")
    # Staggered two-rail support example with the driver rail 12 in aft.
    # Both support stations can differ even with coincident post stations.
    transfer = one["ends"]["front"]["oemCrossChannel"]
    pd = one["cornerLbf"]["front-driver"]
    spacing = 12.0
    pitch = -transfer["driverRailLbf"] * spacing / 12
    # Joint force couples cannot be counted as individual fastener tensions.
    connection = []
    deck_rear = next(c for c in cases if c["id"] == "deck-crowd-rear-driver-2x")
    for case in [one, deck_rear, row]:
        for end in ENDS:
            for side in SIDES:
                arm = case["ends"][end]["independentArms"][side]
                if arm["rootShearLbf"] == 0:
                    continue
                # The rail-web plane lies fore-aft/vertical. Roll needs a
                # pull-away/compression couple through the depth. Pitch can be
                # carried as a fore-aft pair of vertical forces.
                height = cfg["lower"]["webPlateHeightIn"]
                length = cfg[end]["webPlateLengthIn"]
                connection.append(
                    {
                        "case": case["id"],
                        "root": f"{end}-{side}",
                        "rollLbfFt": arm["rollLbfFt"],
                        "pitchLbfFt": arm["pitchLbfFt"],
                        "plateEnvelopeHeightIn": height,
                        "plateEnvelopeLengthIn": length,
                        "rollCoupleMinLbf": abs(arm["rollLbfFt"]) * 12 / height,
                        "pitchCoupleMinLbf": abs(arm["pitchLbfFt"]) * 12 / length,
                    }
                )
    unit_rear = next(c for c in cases if c["id"] == "one-person-post-rear-driver")
    comparison = {
        "parkedDeckOnlyLbf": weights["parkedDeckOnlyLbf"],
        "parkedDeck20StaticLbf": next(c["totalDownLbf"] for c in cases if c["id"] == "deck-balanced-1x"),
        "parkedDeck20At2xLbf": next(c["totalDownLbf"] for c in cases if c["id"] == "deck-balanced-2x"),
        "deckOnlyUnbalancedRearDriver": {
            "cornersLbf": deck_rear["cornerLbf"],
            "rearPaths": deck_rear["ends"]["rear"],
        },
        "frontDisposition": "The four straight 2-inch angles define the Rev 15 model. Actual mirror clearance, joint restraint and load capacity remain unverified.",
        "configuredFrontDeadLoad": installed["front-driver"]["loadCases"]["deck-dead"],
        "configuredFrontStructuralResult": (
            "Nonviable in the direct eccentric-seat model even under parked deck-only dead load. Gross first-order normal stress exceeds the assumed yield comparison."
            if installed["front-driver"]["loadCases"]["deck-dead"]["firstOrderPeakKsi"] > ASSUMED_YIELD_KSI
            else "Parked dead load alone remains below the assumed gross yield comparison. Other load and stability checks still apply."
        ),
        "deckOnlyOnePersonFrontDriver": next(
            c["cornerLbf"] for c in cases if c["id"] == "deck-one-person-front-driver"
        ),
        "onePersonAtFrontDriver": one["ends"]["front"],
        "onePersonAtRearDriver": unit_rear["ends"]["rear"],
        "lightDeadOnlyCornerLbf": next(c["cornerLbf"] for c in cases if c["id"] == "dead-light"),
        "lightDeadAndRearDriverWingCrowd": {"cornersLbf": row["cornerLbf"], "rearPaths": row["ends"]["rear"]},
        "doglegDisposition": dogleg["result"],
        "crossCheckRolledAngle": {
            "designation": "L3x3x1/4",
            "tabulatedAreaIn2": 1.44,
            "tabulatedIweakIn4": 0.491,
            "sharpCornerIweakIn4": angle_properties(3.0, 0.25)["IweakIn4"],
            "basis": "Ochshorn, Structural Elements, table A-4.5. Rolled fillets and toes differ from the rectangular-leg envelope.",
        },
        "separateArms": "A direct web arm removes reliance on OEM channel bending. The rail must take the full eccentric root moment, including the rear fore-aft offset. A load path for both moment components, reversal, and local rail distortion is unresolved.",
    }
    return {
        "revision": 15,
        "findings": comparison,
        "bodyCornerMirrorTemplates": mirror_templates(glb),
        "status": "Preliminary parked vertical-demand and stability screen. Engineering, fabrication, occupancy and travel approval remain open.",
        "reproduce": "python3 tools/study-corner-angles.py --check (Python 3 with the repository geometry dependencies (NumPy), Node, original Rev 14 GLB in site/assets/models, sibling earl-end-channels, or --baseline-glb PATH).",
        "sources": {
            "geometry": "structural/corner-15/design.json",
            "baseline": MODEL_NAME,
            "baselineGlbJsonChunkSha256": digest,
            "survey": "survey-results/measurements.json",
            "oemChannel": "survey-results/underbody.json",
            "loads": "assets/earl-deck-model.json",
            "floor": "structural/floor-09/floor.mjs and structural/corners-12/design.json",
            "saddles": "structural/index.html and structural/seam-truss/design.json",
            "panels": "assets/earl-dj-panel-register.csv",
            "equipment": "Rev 14 scene generator_hoist and sub_rack, active sound objects, structural/generator-hoist/design.json",
            "angleReference": "https://www.aisc.org/aisc/publications/current-standards/aisc-360",
            "localSlendernessReference": "https://www.aisc.org/globalassets/aisc/publications/standards/a360-16w-rev-june-2019.pdf#page=75",
            "propertyComparison": "https://www.jonochshorn.com/structuralelements/Ochshorn-Structural-Elements-3.3.pdf#page=247",
        },
        "geometry": geom,
        "weights": weights,
        "method": {
            "floor": "Vertical load at (x,z) resolves by transverse lever fractions onto straight lines through the two driver and two passenger post centers. Each side resolves by longitudinal lever equilibrium to its front and rear posts. Off-footprint loads can give negative reactions. This is one statically admissible load split for a four-support floor. Actual sharing requires stiffness, seat contact, bracing and chassis twist.",
            "signs": "Positive corner force loads the post downward. Positive rail reaction acts upward on the attached structure. Negative rail reaction needs a positive hold-down; a bearing-only seat would separate and the load path would change.",
            "oem": "Counterfactual extended crossmember working at a common channel station with two rail-web reactions. Rd=Psum/2 + sum(P*z)/railSpacing. Rp=Psum-Rd. Each extension develops P times the lateral outreach and P times the fore-aft offset. The photographed channels terminate inboard of the posts. Extension, bearing, torsion, reinforcement and rail attachments are unverified. Tow hooks carry zero credited deck load.",
            "arms": "Candidate separate rail-web arms. Each sees its signed corner force, roll = P*(zPost-zWeb), pitch = P*(xPost-xWeb). These are orthogonal interface moment demands. Do not add opposite-side counterweight or crossmember restraint without a designed cross-tie.",
            "split": "For two rail-web vertical reactions at distinct stations, outstanding pitch = sum(P*xPost)-sum(R*xRail). A fore-aft force couple or a moment-resisting path must close this residual. The same moment after shifting the reference station is an equilibrium check.",
            "angle": "Sharp-corner gross L without root fillets or holes. Iweak=Ileg+Ixy, Istrong=Ileg-Ixy for the signed area product. E from iteration-06 materials. Euler Pe=pi^2 E I/(KL)^2 is an ideal elastic bifurcation reference. Eccentric one-leg load at leg midpoint and half-thickness produces P*e with biaxial bending. Evaluate P/A plus bending at every corner. Optional approximate amplification 1/(1-P/Pe) per principal direction; null when P reaches elastic instability. Inelastic buckling, torsion, local buckling, sway and imperfections can intervene earlier. For axial leg slenderness only, compare b/t with 0.45 sqrt(E/Fy) using the trial yield stress (AISC 360 Table B4.1a).",
            "connection": "Each listed couple force is |M|/d using the entire displayed plate depth or length as an optimistic upper bound on separation. Actual resultant separation, prying, web deformation and group shear/tension interaction are unknown. Values are group force resultants.",
        },
        "geometryCheck": "Four seat, post, length and web work points rebuilt in memory on the original Rev 14 donor from the current corner-15 design. The --candidate-glb option checks an existing export separately.",
        "loadCases": cases,
        "configuredStraightPostDemand": installed,
        "parkedDeckOnlyAngleTrials": deck_angles,
        "roadInputs": {
            "state": "Separate unoccupied road configuration; no numerical road reaction or acceleration envelope established.",
            "retainedInventoryAndWeightsLbf": None,
            "foldedOrStowedComponentCGIn": None,
            "roadDeadFourCornerReactionsLbf": None,
            "measuredAxleAndWheelWeightsLbf": None,
            "brakingLongitudinalG": None,
            "corneringLateralG": None,
            "verticalShockG": None,
            "windSideAndUpliftLbf": None,
            "restraintCoordinatesAndStiffness": None,
            "chassisArticulationAndFatigueSpectrum": None,
            "method": "Survey the unoccupied, retained travel trim with guards, wings, plywood and gear in their actual positions. Static weights act through road CGs. For each retained item use inertial force opposite acceleration, F = -W*(a/g), and moment r cross F at each restraint. Combine gravity and signed road accelerations according to the future vehicle load basis. The parked crowd multiplier belongs only to the occupied study.",
        },
        "angleTrials": angles,
        "modulusPsi": e,
        "frontMirrorBypass": dogleg,
        "connectionExamples": connection,
        "splitStationExample": {
            "case": one["id"],
            "driverRailAftOfBothPostsIn": spacing,
            "passengerRailAftOfBothPostsIn": 0,
            "appliedLbf": pd,
            "driverRailLbf": transfer["driverRailLbf"],
            "passengerRailLbf": transfer["passengerRailLbf"],
            "outstandingPitchLbfFt": pitch,
            "basis": "Hypothetical stagger, other dimensions from front transverse example.",
        },
        "outstanding": "No certified material, residual thickness, stiffness, actual rail centers, attachment group, or rail fatigue rating. Check combined axial/biaxial/flexural-torsional and local buckling, post-seat eccentricity, seat bearing, plate prying, welds, net section, block shear, tear-out, local web/flange response and rail distortion. Trace a lateral and uplift path, measure loaded clearances, and analyze wind, guards, braking, synchronized forcing, fatigue, loss of support, vehicle roll, axle loads and chassis motion before engineering disposition.",
    }


def verify(results):
    """Independent section and reaction regressions, including a nonrectangular footprint."""
    # Integrate the same unrounded unit-square geometry independently as a polygon.
    for row in results["angleTrials"]:
        section = row["section"]
        b, t = section["legIn"], section["thicknessIn"]
        points = [(0.0, 0.0), (b, 0.0), (b, t), (t, t), (t, b), (0.0, b)]
        area = integral_u2 = 0.0
        c = section["centroidLocalIn"][0]
        for (x, y), (xx, yy) in zip(points, points[1:] + points[:1]):
            cross = x * yy - y * xx
            area += cross / 2
            u = (x + y) / math.sqrt(2)
            uu = (xx + yy) / math.sqrt(2)
            integral_u2 += cross * (u * u + u * uu + uu * uu) / 12
        close(area, section["areaIn2"])
        close(integral_u2 - area * 2 * c * c, section["IweakIn4"])
    corners = {k: dict(p) for k, p in results["geometry"]["corners"].items()}
    corners["front-passenger"]["xIn"] += 22
    corners["rear-driver"]["zIn"] += 7
    for k, pt in corners.items():
        r = corners_from_loads([Load(750.0, pt["xIn"], pt["zIn"])], corners)
        for name, value in r.items():
            close(value, 750.0 if k == name else 0.0)
    split = results["splitStationExample"]
    close(split["driverRailLbf"] + split["passengerRailLbf"], split["appliedLbf"])
    close(
        split["driverRailLbf"] * split["driverRailAftOfBothPostsIn"]
        + split["passengerRailLbf"] * split["passengerRailAftOfBothPostsIn"]
        + split["outstandingPitchLbfFt"] * 12,
        0.0,
    )


def verify_candidate(source, result, *, build=False):
    """Build current geometry in memory or inspect an existing baked candidate."""
    import numpy as np
    from body_workshop import surfaces, world_meshes
    from corner_angles15 import install_corner_angles
    from survey_deck import mesh_bounds

    model = runpy.run_path(str(ROOT / "tools/build-animated-eyes.py"))["Model"](source)
    if build:
        install_corner_angles(model, read("structural/corner-15/design.json"))
    live = list(world_meshes(model))

    def bounds(entry):
        return mesh_bounds(model, *entry) / INCH

    (bumper,) = [entry for entry in live if entry[0]["name"] == "Bus__Front bumper"]
    x0 = bounds(bumper)[0, 0]
    for key, point in result["geometry"]["corners"].items():
        end, side = key.split("-")
        group = {}
        for entry in live:
            meta = entry[0].get("extras", {})
            if (
                meta.get("end") == end
                and meta.get("side") == side
                and meta.get("floor_layer") == "corner supports"
            ):
                group[meta["floor_role"]] = entry
        seat, web, post = [
            bounds(group[role])
            for role in ("upper bearer seat", "provisional bolt-on web plate", "corner angle post")
        ]
        s = result["geometry"]["ends"][end]["modeledSection"]
        dz = 1 if side == "driver" else -1
        (beam,) = [
            bounds(entry)
            for entry in live
            if entry[0].get("extras", {}).get("floor_role") == "Continuous side bearer"
            and bounds(entry).mean(0)[2] * dz > 0
        ]
        # Measure the baked heel, legs and centroid on the actual horizontal cap.
        # This detects a swapped orientation or stale thickness at identical bounds.
        tris = np.concatenate([tri for _, tri in surfaces(model, *group["corner angle post"])]) / INCH
        cap = tris[np.all(np.isclose(tris[:, :, 1], post[1, 1], rtol=0, atol=0.0001), axis=1)]
        if not len(cap):
            raise ValueError(f"{key}: missing upper post section")
        cross = np.cross(cap[:, 1] - cap[:, 0], cap[:, 2] - cap[:, 0])
        areas = np.abs(cross[:, 1]) / 2
        centroid = np.average(cap.mean(axis=1), axis=0, weights=areas)
        np.testing.assert_allclose(
            [areas.sum(), post[1, 0] - post[0, 0], post[1, 2] - post[0, 2]],
            [s["areaIn2"], s["legIn"], s["endFaceLegIn"]],
            rtol=0,
            atol=0.0001,
            err_msg=key + " post cross section",
        )
        expected = [
            point[k] for k in ("xIn", "zIn", "rootXIn", "rootZIn", "postXIn", "postZIn", "unbracedIn")
        ]
        physical = [
            seat.mean(0)[0] - x0,
            beam.mean(0)[2],
            web.mean(0)[0] - x0,
            dz * min(abs(web[:, 2])),
            centroid[0] - x0,
            centroid[2],
            post[1, 1] - post[0, 1],
        ]
        np.testing.assert_allclose(physical, expected, rtol=0, atol=0.0001, err_msg=key)


def rounded(obj):
    if isinstance(obj, float):
        return round(float(obj), 6) or 0.0
    if isinstance(obj, dict):
        return {k: rounded(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rounded(v) for v in obj]
    return obj


def compare_published(expected, actual, path=()):
    """Compare finite results in their stated units. Report the first changed field."""
    where = ".".join(map(str, path)) or "load-study"
    if isinstance(expected, dict) and isinstance(actual, dict):
        if expected.keys() != actual.keys():
            raise ValueError(f"{where}: different fields {sorted(expected.keys() ^ actual.keys())}")
        for key, value in expected.items():
            compare_published(value, actual[key], (*path, key))
        return
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            raise ValueError(f"{where}: row count {len(expected)} vs {len(actual)}")
        for i, (left, right) in enumerate(zip(expected, actual)):
            compare_published(left, right, (*path, i))
        return
    if path == ("sources", "baselineGlbJsonChunkSha256"):
        # Keep the archival identities well formed; unrelated GLB metadata is
        # allowed to differ between builds. Actual geometry is verified separately.
        if all(
            isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)
            for v in (expected, actual)
        ):
            return
    elif type(expected) in (int, float) and type(actual) in (int, float):
        if (
            math.isfinite(expected)
            and math.isfinite(actual)
            and math.isclose(expected, actual, rel_tol=1e-7, abs_tol=1e-4)
        ):
            return
    elif type(expected) is type(actual) and expected == actual:
        return
    raise ValueError(f"{where}: published {expected!r}, recomputed {actual!r}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline-glb", type=Path)
    p.add_argument(
        "--candidate-glb",
        type=Path,
        help="also compare four pickup and post coordinates with this baked Rev 15 model",
    )
    p.add_argument("--check", action="store_true", help="verify fields and numerical results without writing")
    args = p.parse_args()
    source = args.baseline_glb or SITE / "assets/models" / MODEL_NAME
    if not args.baseline_glb and not source.exists():
        source = ROOT.parent / "earl-end-channels/site/assets/models" / MODEL_NAME
    if not source.is_file():
        p.error(f"Original Rev 14 source missing at {source}. Supply --baseline-glb PATH.")
    results = run(source)
    verify(results)
    verify_candidate(source, results, build=True)
    candidate = args.candidate_glb
    if candidate is None and args.check:
        local_model = SITE / "assets/models" / "baaabs-earl-iteration15.glb"
        if local_model.is_file():
            candidate = local_model
    if candidate is not None:
        verify_candidate(candidate, results)
    published = rounded(results)
    if args.check:
        try:
            compare_published(json.loads(DEST.read_text()), published)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"load-study.json: {exc}") from exc
        print("Verified load-study.json")
    else:
        DEST.parent.mkdir(parents=True, exist_ok=True)
        DEST.write_text(json.dumps(published, indent=2, allow_nan=False) + "\n")
        print(DEST.relative_to(ROOT))


if __name__ == "__main__":
    main()
