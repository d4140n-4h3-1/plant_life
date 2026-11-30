# Tree placement in woodland scenes

- Use [common alder](assets/deciduous/common-alder/README.md) in small groups along damp, narrow stream banks, around springs, and beside shaded pond edges. Its upright crown fits tighter corridors. In Birch Glade, start with the banks of Fern Stream near Alder Spring.
- Use [white willow](assets/deciduous/white-willow/README.md) as a scattered accent on sunny, open riverbanks or broad pond margins. Leave room for its roughly 12 m crown and drooping shoots. In Birch Glade, favor open stretches of Birch River where the canopy can overhang the bank without blocking a crossing.
- Place each ground-level trunk pivot on the bank above the ordinary waterline. Keep trails and wading routes clear. Use seeded variants and rotate instances when placing several in view.

# Grass placement along streams

- Use [floating sweet-grass](assets/grasses/floating-sweet-grass/README.md) where the channel is only a few centimeters deep. Let its long blades trail toward the water and keep deeper runs and crossings open.
- Use [creeping bent](assets/grasses/creeping-bent/README.md) to cover exposed mud immediately above the waterline in broken mats.
- Use [tufted hairgrass](assets/grasses/tufted-hairgrass/README.md) for scattered taller tussocks on the damp upper edge. Birch Glade scatters these three from the channel bank sections and checks the terrain and water surfaces before placing them.

# Fallen sticks on the woodland floor

Use a mostly bare mix beneath established trees. Add a few sticks with curled
dead leaves near leaf litter or recently fallen branches. The
[fallen-stick Python builder](assets/props/fallen-sticks/README.md#generate-a-varied-batch)
accepts `--seed`, `--count`, and `--kind mixed|bare|leafy`. Record the seed when
building a scene and draw from several GLBs with varied rotations to break up
repetition.

# Generating Fern Falls

Use the [Fern Falls Python builder](environments/fern-falls/README.md) for the
connected rivers, waterfall, cliff, cave, and river vegetation. Run it through
Blender from the repository root. Pass a seed and a separate output directory
for each variant. Keep generated Blend, GLB, and preview files outside Git.
The authored route and river connections stay fixed across seeds. Use the
exported `_FLOW_SPEED` field when wiring a swimming controller.
