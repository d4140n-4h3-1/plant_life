# Fern Falls

A prototype terrain for testing plateau traversal and deep water. The uphill
trail climbs at about 25% grade and starts beside a separate ledge route into the
cave. The cavern extends 12 m behind the cliff and its side entrance stays clear
of the falling curtain.

Fern River varies around a nominal 15 m width and has a 3.6 m nominal center
depth, a shallow gravel entry
on the opposite bank, and a deeper local plunge pool. A 3.8 m waterfall feeds it
from the plateau. The falling water forms a continuous sheet with variable
mesh thickness and follows a ballistic arc at 9.81 m/s², with broken foam spreading
downstream from the impact. The falling water and spray use animated Blender
materials.

Run from the repository root with Blender 4.3 or later:

```bash
blender -b --python-exit-code 1 --python environments/fern-falls/tools/build_fern_falls.py -- \
  --output-dir /tmp/fern-falls --render --glb
```

The Blender scene includes riverbank, trail, and cave cameras. The optional GLB
exports the geometry and materials with width and depth metadata. The cliff
color, normal, and roughness maps are generated at build time and embedded in
both outputs. Recreate the animated water and volumetric spray in the engine. The exported shape represents gravity without runtime water
simulation. Terrain
collision, movement, and swimming belong to the consuming game.
