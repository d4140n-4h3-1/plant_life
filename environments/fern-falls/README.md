# Fern Falls

A prototype terrain for testing plateau traversal and deep water. The uphill
trail climbs at about 25% grade and starts beside a separate ledge route into the
cave. The cavern extends 12 m behind the cliff and its side entrance stays clear
of the falling curtain.

Fern River varies around a nominal 15 m width and has a 4.2 m nominal center
depth, a shallow gravel entry
on the opposite bank, and a deeper local plunge pool. A 3.8 m waterfall feeds it
from the plateau. The falling water forms a continuous sheet with variable
mesh thickness and follows a ballistic arc at 9.81 m/s², with broken foam spreading
downstream from the impact. The Blender preview varies clarity and roughness with aeration and adds
animated mist and ballistic impact droplets. River water-crowfoot and willow pondweed grow in depth-based clusters
below the surface, outside the main plunge pool.

Run from the repository root with Blender 4.3 or later:

```bash
blender -b --python-exit-code 1 --python environments/fern-falls/tools/build_fern_falls.py -- \
  --output-dir /tmp/fern-falls --seed 0 --render --glb
```

The Blender scene includes riverbank, trail, cave, and underwater cameras,
plus a cliff view at 1.7 m above the gravel bank.
The underwater volume follows the riverbed and applies wavelength-dependent
absorption and forward light scattering. Its material is authored for Blender
Cycles and can be used as a reference for an engine shader. The optional GLB
exports the geometry and materials with width and depth metadata. The cliff
color, normal, and roughness maps include soil seams, damp stone, and moss.
The cliff mesh follows the same beds with recessed seams, undercut ledges, and
large bluff formations that shape its silhouette. The rock near the waterfall
is darker and smoother where it stays wet. Seeded vines cling to the upper
cliff, clear of the waterfall and above the cave approach.
The maps are generated at build time and embedded in
both outputs. Recreate the animated water and volumetric spray in the engine. The exported shape represents gravity without runtime water
simulation. Terrain
collision, movement, and swimming belong to the consuming game.

## Connected river reaches

The 11.5 m upper river has a 3.4 m center depth. It narrows into a 3.8 m
outlet that stays 1.8 m deep at its center. The upper river ends at the
waterfall lip, and the waterfall empties into the lower Fern River.

Both river meshes export a per-vertex `_FLOW_SPEED` attribute in m/s, along
with downstream directions in Blender coordinates. The upper current
accelerates through the constriction. A game can sample the field to drive
swimming or drifting. The Blender scene includes a connected-rivers camera.

## Procedural variants

Run the builder with a different integer `--seed` to vary fractures, cliff
textures, trees, talus, river plants, foam, and spray. Seed 0 reproduces the
authored preview. The seed does not move the cave, route, or waterfall lip, so
variants stay compatible with the same traversal layout. The scene and lower
river GLB metadata record the seed.

Blender Python callers can add the `tools` directory to their module search
path and call `build_fern_falls.build(output_dir, seed=17, glb=True)`. The
builder resets the active Blender file, so run it in a dedicated process or
file. It always saves a Blend file. `glb=True` adds a GLB and `render=True`
adds a riverbank still.

## Broad river surface

The lower Fern River uses a muted blue-green depth tint and a tileable,
procedurally generated wind-ripple normal map. Long crests and a weaker set
of crossing waves break up the reflected light without moving the shoreline.
A low-roughness clearcoat picks up the same ripple normals for a sharper sheen
at grazing angles. The GLB exports the coat through `KHR_materials_clearcoat`.
The GLB embeds a static normal-map snapshot. The Blender scene animates the
map along the river separately from the waterfall.

## Pooled water

The upper river spreads into a nearly level pool immediately above the narrow
waterfall lip. A build-time terrain pass fills depressions on the plateau and
riverbank to their lowest spill elevation, treating the active channels and
terrain edges as drains. It adds one static mesh per terrain surface and
skips fill levels with less than 2.5 cm of retained depth.
The pool geometry exports to GLB. The `Waterfall lip pools` camera shows the
wide lip pool and nearby rain-fed rock hollows.

## Waterfall lip and collision preview

The thick waterfall mesh begins 0.9 m upstream and rolls over the lip
continuously. Its first edge meets the upper river on level water. Blender
bakes individual spray paths under gravity, sweeping drops against the bluff,
riverbed, ledge, nearby rocks, and lower river surface. Contacts deflect the
drops and remove energy. The saved keyframes play without a live solver.
Regenerate after changing colliders to update the spray cache. The GLB contains
the connected water geometry. The collision bake is part of the Blender scene.

## Bed-following shoreline

The lower river surface is cut against the triangulated riverbed at the water
level. Its shoreline follows gravel bars and submerged ground. Only wet
terrain connected to the main channel receives the river surface. The GLB
exports a `_WATER_DEPTH` field in meters for depth tint and current falloff.
The cut runs at build time. Regenerate after editing the bed or water level.

The upper river samples the plateau bed crosswise at each row. It finds the
first exposed bank on each side and uses measured depth for tint and current.
The last 0.55 m feathers into the fixed waterfall throat. The thick waterfall
approach shares the same shore samples as the upper river.

The upper bed has a rounded U-shaped cross-section. The waterfall stays level
across the lip and opens into a U-shaped curtain as its center travels farther
toward the river. The foam and preview spray follow that bowed landing line.

## Continuous river drop preview

Use `--river-drop` or `build(output_dir, river_drop=True)` to extend the upper
river mesh over the lip with the same river material. The mesh has a closed
back and sides. The cliff rim and the underside of the water at the lip both
follow the generated U-shaped bed. Gravity stretches and thins the drop below
the lip.
The preview retains collision-baked droplets at impact. The decorated curtain
remains the default build.

The upper surface extends inside both rock banks at the crest. This overlap
continues into the start of the drop and tapers downstream, so the visible
water edge stays in contact with the rock at the lip. In continuous-drop mode the
back of the upper water body reaches into the bed. The overlap tapers to zero
at the lip, where the underside still fits the shared rock rim.

The bank vertex tint fades into dry grass and trail. The river uses measured
depth for its shallow tint and fades its fine surface ripples near the shore
in Blender. The bank and water tints both export with the GLB. The upper and lower river
also bake depth-dependent opacity into water vertex colors. Shallow edges
reveal gravel and the deeper channel obscures it. The curtain uses the same
opacity at the level join, then uses the falling sheet's local thickness
and aeration over the drop.

The styled waterfall shares the upper river material and depth tint across
its level join. It has no refracting end cap at that join. Its exported
`_WATER_AERATION` field marks the transition into whitewater and drives
animated ripples, transmission, and roughness in Blender.

The styled curtain's underside follows the riverbed through the level
approach and meets the sampled rock rim at the lip. The full channel depth
feeds the drop. The builder uses gravity to accelerate and thin each strip,
and traces against the actual cliff mesh to fit the underside on contact. Both flanks
widen into deeper side faces immediately below the rock rim. Each face spans
the front and back of the falling water from crest to impact. At the upstream
join the visible surface uses matching position, depth, and tint.

In the Blender preview, the styled fall alternates between partly
transmissive runs and brighter, rougher bands of foam. Use the cameras
`Through the falls from the river` and `From behind the falls` to see how the
curtain refracts the scene at a water IOR of 1.333. The GLB uses blended vertex opacity and includes the impact foam geometry.
The moving foam and its changing refraction are authored in Blender.

The `Daylight across the shallows` camera shows the near bank at player height.
Gravel darkens at the waterline, grasses grow in broken shoreline patches,
and partially submerged rock frames the aerated water below the falls.
The Blender scene uses an atmospheric sky and warm directional daylight.
Foam fragments carry a fading coverage mask in the GLB.

The `Fractured cliff close-up` camera shows how dipping faults interrupt the
cliff beds. The rock geometry and baked texture maps use the same fault
positions. Mineral stains and lichen vary the rock between the soil seams.

The styled waterfall's clear crest has less ripple distortion and a smoother
surface, so it can reflect the actual scene sky at grazing angles. The
`Sky reflection at the falls` camera shows that view in Blender. The GLB
exports the `_WATER_CREST` mask. Its appearance in-game depends on the
renderer lighting and reflections.

Cliff soil seams feather into the rock through mineral dust and exposed stone
chips. An uneven sediment apron blends the foot of the cliff into the cave
approach. Loose shore rocks sit partially embedded in the gravel.

The generated plateau, cliff panels, and cave vault are welded into one mesh
at their shared edges. The two surfaces still use their own materials, and the
cliff keeps its projected texture UVs. The GLB exports this stitched terrain
under `Plateau and uphill trail`.
