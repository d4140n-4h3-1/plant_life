# Wild bee nest

An exposed honeybee nest with four wax combs hanging from an oak branch. Both
faces of each comb have recessed hexagonal cells, irregular wax cappings,
and modeled worker bees.
The origin is at the branch attachment for hanging placement. Cell openings
are enlarged slightly so the honeycomb reads at game-camera distances.
The reference prop is 0.85 m wide and uses 134,621 triangles.

- [Editable Blender model](wild-bee-nest.blend)
- [GLB with embedded materials](wild-bee-nest.glb)
- [Studio render](renders/wild-bee-nest-full.png)
- [Comb and bee close-up](renders/wild-bee-nest-detail.png)

The [wax swatch](source/wax_swatch.png) was generated with OpenAI ImageGen and
provides the base for the wax, capping, and cell-interior PBR maps. The branch
reuses the catalog's English oak bark texture.

## Build

Run from the repository root with Blender 4.3.

```sh
blender --background --python-exit-code 1 \
  --python assets/props/wild-bee-nest/tools/build_wild_bee_nest.py
```

Pass `-- --seed 27 --no-renders` for a reproducible variant. Pass
`-- --random --no-renders` for a fresh seed. The seed varies the comb
outlines, cell cappings, wax curvature, and worker placement. Add `--lods`
after the separator to export two simplified distance meshes.
