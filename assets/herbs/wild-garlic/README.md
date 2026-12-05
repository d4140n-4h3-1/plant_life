# Wild garlic

*Allium ursinum*. A woodland clump with smooth, lance-shaped leaves and rounded clusters of white, six-petalled flowers. The reference clump is 0.41 m tall and uses 3,064 triangles, with a ground-level pivot.

- [Editable Blender model](wild-garlic.blend)
- [GLB with baked wind](wild-garlic.glb)
- [GLB with a wind rig](wild-garlic-rigged.glb)
- [Texture maps](textures/)
- [Studio render](renders/wild-garlic-full.png)

The [leaf](source/leaf_swatch.png) and [petal](source/petal_swatch.png)
surface swatches were generated with OpenAI ImageGen. The Blender builder
applies them to procedural leaf silhouettes and flower geometry and derives
the surface relief maps from the swatches.

## Build

From the repository root, run:

```sh
blender --background --python-exit-code 1 --python assets/herbs/wild-garlic/tools/build_wild_garlic.py
python3 assets/tools/bake_plant_wind.py assets/herbs/wild-garlic/wild-garlic.glb
python3 assets/tools/rig_plant_wind.py assets/herbs/wild-garlic/wild-garlic.glb
```

Pass `-- --seed 27 --no-renders` to reproduce a variant or
`-- --random --no-renders` to generate a new one. Add `--lods` after
the separator to export two simplified distance meshes.
