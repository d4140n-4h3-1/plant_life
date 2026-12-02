"""Non-destructive static mesh LOD exports for Blender 5."""
import json
from pathlib import Path
import bpy

PROFILES = {
    "conifers": (10000, 4000, 1000),
    "deciduous": (10000, 4000, 1000),
    "shrubs": (2000, 800, 200),
    "ferns": (1000, 400, 100),
    "grasses": (100, 40, 8),
    "wildflowers": (500, 200, 50),
    "rocks": (4000, 1600, 400),
}
RATIOS = (0.5, 0.2, 0.05)

def triangles(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)

def export_lods(source, output, stem, category):
    """Export independent static LODs; retain original LOD0 and materials."""
    if source.type != "MESH" or source.modifiers or source.data.shape_keys:
        raise ValueError("LOD generation requires an unmodified static mesh")
    output = Path(output)
    original = triangles(source.data)
    if not original:
        raise ValueError("Empty source mesh")
    caps = PROFILES[category]
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    levels = [{"level": 0, "file": stem + ".glb", "triangles": original}]
    try:
        for level, (ratio, cap) in enumerate(zip(RATIOS, caps), 1):
            target = max(1, min(cap, int(original * ratio)))
            clone = source.copy()
            clone.data = source.data.copy()
            mesh = clone.data
            bpy.context.collection.objects.link(clone)
            try:
                clone.name = f"{stem}_LOD{level}"
                bpy.ops.object.select_all(action="DESELECT")
                clone.select_set(True)
                bpy.context.view_layer.objects.active = clone
                mod = clone.modifiers.new("LOD reduction", "DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.use_collapse_triangulate = True
                mod.ratio = min(1.0, target / original)
                bpy.ops.object.modifier_apply(modifier=mod.name)
                count = triangles(clone.data)
                if not count or count > levels[-1]["triangles"]:
                    raise RuntimeError(f"Invalid LOD{level} triangle count: {count}")
                filename = f"{stem}_LOD{level}.glb"
                bpy.ops.export_scene.gltf(filepath=str(output / filename),
                    export_format="GLB", use_selection=True,
                    export_tangents=True, export_extras=True)
                levels.append({"level": level, "file": filename,
                    "triangles": count, "target_triangles": target,
                    "target_met": count <= target})
            finally:
                result_mesh = clone.data
                bpy.data.objects.remove(clone, do_unlink=True)
                if result_mesh.users == 0:
                    bpy.data.meshes.remove(result_mesh)
                if mesh != result_mesh and mesh.users == 0:
                    bpy.data.meshes.remove(mesh)
    finally:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
    manifest = {"schema_version": 1, "category": category,
                "static_only": True, "levels": levels}
    (output / f"{stem}_lods.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
