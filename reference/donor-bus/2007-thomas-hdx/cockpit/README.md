# Earl’s driver station

Morton School District photographed this particular 2007 Saf-T-Liner HDX RE. Earl’s images determine the installed controls. The Thomas manual identifies the control groups and shows examples from later buses. Its page 3.19 notes that districts could specify different side consoles. [Auction gallery](../auction-4108380/README.md) · [Thomas HDX operator’s manual, pp. 3.1 and 3.19](https://www.dtnatechlit.com/portal-public/aem-html-content-en-6-30-23/content/dam/indexed/dtna/pdfs/en_us/thomas-built-buses/drivers-manuals/Saf-T-Liner%2BHDX%2BOperator%27s%2BManual.pdf#page=25)

| Evidence | How the model uses it |
| --- | --- |
| [Stairwell, 02](../auction-4108380/02-entry-stairwell.jpg) and [driver’s station, 03](../auction-4108380/03-driver-station.jpg) | The sash, entrance jambs and first step register the two cameras. Paired lines of sight locate the wheel hub, red rocker, cushion welt and dash brow. The wheel’s side profile sets its diameter and tilt. Its two pierced spokes follow outlines in 03. |
| [Instrument cluster, 04](../auction-4108380/04-instrument-cluster.jpg) | Six shared gauge centers register the close-up to 03. Two unused centers check the registration. The side profile and aisle-end brow in 02 fix a support plane for the dashboard. The model projects the controls onto that plane at their estimated relief. |
| Left console in 03 | Alternating rocker columns set a planar fit to the two rows. The remaining columns check it. The red rocker anchors the cabinet in three dimensions. The horizontal defroster slot uses its own plane. A contemporary operator describes the two rows and the aft mirror controls. [March 2007 HDX operator account](https://forums.schoolbusfleet.com/topic.asp?TOPIC_ID=15614) |
| Exterior and interior views, 01, 03, 06–08 and 14 | The roof elbows carry handed mirror heads with upper flat, middle convex and lower crossview glass. Rosco product photographs and the Thomas parts diagram give the glass profiles. The passenger mirror and the two windshield fans follow the interior photographs. [Thomas 2006 parts catalog, section 5](https://midwestbussales.com/wp-content/uploads/2023/10/Parts-Accessories-Manual-TBB-85410394-2006.pdf#page=178) · [Rosco IntegraStyle](https://roscomirrors.com/product/view/integrastyle) · [Thomas mirror catalog drawing](https://www.nbpbus.com/uploads/b/cf9cdc60-03f3-11eb-8ec3-c38c9adc53d3/a6dd7cb0-2286-11ef-bd5e-7b1174ab8416.pdf#page=184) |

| Morton’s driver-station photograph | Model from the recovered camera position |
| --- | --- |
| ![Earl’s photographed driver station](../auction-4108380/03-driver-station.jpg) | ![Earl model viewed from photo 03’s camera](registered-station.jpg) |

Pixel coordinates in [stereo.json](stereo.json), [panels.json](panels.json) and [mirrors.json](mirrors.json) use the original JPEGs, with the origin at the upper left. Model coordinates use metres aft of Earl’s front bumper, up from the cabin landing, and toward the driver from the centerline. The cushion weave is a small lighting-normalized sample of Earl’s seat.

The metric scale depends on the existing sash and entrance estimates. Varying the sash and focal assumptions gives an outer wheel diameter of about 0.41–0.45 m. The independent rim check in 03 misses the photographed edges by up to 13 pixels. The cabinet depth, concealed returns, mirror casing depth and control relief remain approximate. The mirror fit keeps the two housings inside the forward sheep panels while matching the photographed glass. The generator keeps the dashboard behind the curved glass and rubber seals.

Run `python3 tools/earl_cockpit_stereo.py` for the landmark estimates, ray separation, held-out rim error and scale sensitivity. A direct measurement of the clear driver sash or steering-wheel diameter would tighten the scale. Matching the hub, red rocker or brow in a new oblique photograph gives another sightline to those existing landmarks.
