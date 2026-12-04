# BAAABS 3D models

For logos, render stills, fonts and downloadable reports, see the [site asset directory](../README.md).

| Collection | Where to start |
| --- | --- |
| Deep playa artwork | [Playa model catalog](playa/README.md) with Blender-ready GLBs, editable source and artist references |
| Earl and the raised dance deck | [Complete perforated vehicle](perforated-assembly.glb), including the folding deck and installed skin |
| Earl’s doors and windows | [Passenger entrance close-up](https://baaabs.org/model/#entry) and [whole-bus controls](https://baaabs.org/model/#earl) |
| Exterior shell revisions | The `baaabs-panelized-v*.glb` files in this directory track successive panel assemblies |
| Structural and transport studies | The `baaabs-subframe-study-*` and `baaabs-panel-mounting-*` files include historical design variants and exploded views |

The [full perforated assembly](perforated-assembly.glb) and [uncut stock sheet](perforated-stock.glb) use the finite McNICHOLS stock defined in [panel-skin.json](../panel-skin.json). Each registered panel also has a standalone GLB at `perforated-panels/<ID>.glb`. These files contain physical through-holes, cut edges and sheet thickness. The interactive vehicle uses a lighter representation during navigation.

The interactive vehicle GLB named in [vehicle-release.json](../vehicle-release.json) includes four one-second opening clips. `Earl | Passenger entrance` moves the two leaves together. `Earl | Window sashes`, `Earl | Emergency exits`, and `Earl | Luggage hatches` operate the other openings. Each clip starts closed and ends open.

See the [interactive build workshop](../../the_build.html) for the current configuration.
