# European beech

*Fagus sylvatica*. A broad-crowned woodland tree with smooth grey bark and oval, gently scalloped leaves. The reference tree is 14.29 m tall and uses 6,928 triangles. The pivot is at ground level.

- [Editable Blender model](european-beech.blend)
- [Y-up GLB with baked wind](european-beech.glb)
- [GLB with a wind rig](european-beech-rigged.glb)
- [512 × 512 texture maps](textures/)
- [Studio preview](renders/european-beech-full.png)
- [Bark close-up](renders/european-beech-bark.png)

## Texture sources

The [bark](source/bark_swatch.png) and [leaf](source/leaf_swatch.png) swatches
were generated with OpenAI ImageGen as evenly lit material scans. The builder
matches opposing bark edges for tiling and derives height, normal, and ORM maps
from the swatch. The foliage atlas uses the generated leaf surface with the
species-specific cutout produced by the Python builder.

## Build

Use Blender 4.3 from the repository root.

```sh
blender --background --python-exit-code 1 --python assets/deciduous/european-beech/tools/build_european_beech.py
python3 assets/tools/bake_plant_wind.py assets/deciduous/european-beech/european-beech.glb
python3 assets/tools/rig_plant_wind.py assets/deciduous/european-beech/european-beech.glb
```

Pass `-- --seed 27 --no-renders` to reproduce a variant or
`-- --random --no-renders` to choose and print a fresh seed.
Variants go under the species' `variants/` directory by default.
Use `--output-dir` after the separator to set a different destination, or
`--lods` to export two simplified distance meshes.
