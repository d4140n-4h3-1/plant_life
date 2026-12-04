# European aspen

*Populus tremula*. An upright woodland tree with pale, marked bark and rounded leaves on long stalks. The reference tree is 15.05 m tall and uses 5,794 triangles. The pivot is at ground level.

- [Editable Blender model](european-aspen.blend)
- [Y-up GLB with baked wind](european-aspen.glb)
- [GLB with a wind rig](european-aspen-rigged.glb)
- [512 × 512 texture maps](textures/)
- [Studio preview](renders/european-aspen-full.png)
- [Bark close-up](renders/european-aspen-bark.png)

## Texture sources

The [bark](source/bark_swatch.png) and [leaf](source/leaf_swatch.png) swatches
were generated with OpenAI ImageGen as evenly lit material scans. The builder
matches opposing bark edges for tiling and derives height, normal, and ORM maps
from the swatch. The foliage atlas uses the generated leaf surface with the
species-specific cutout produced by the Python builder.

## Build

Use Blender 4.3 from the repository root.

```sh
blender --background --python-exit-code 1 --python assets/deciduous/european-aspen/tools/build_european_aspen.py
python3 assets/tools/bake_plant_wind.py assets/deciduous/european-aspen/european-aspen.glb
python3 assets/tools/rig_plant_wind.py assets/deciduous/european-aspen/european-aspen.glb
```

Pass `-- --seed 27 --no-renders` to reproduce a variant or
`-- --random --no-renders` to choose and print a fresh seed.
Variants go under the species' `variants/` directory by default.
Use `--output-dir` after the separator to set a different destination, or
`--lods` to export two simplified distance meshes.
