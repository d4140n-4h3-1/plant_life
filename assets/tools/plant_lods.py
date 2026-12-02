"""Export static plant LODs using the original materials and texture maps."""
from collections import defaultdict
import json

import bmesh
import bpy


LEVEL_RATIOS = (.55, .22)


def triangles(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def cutout_materials(mesh):
    return {
        index for index, material in enumerate(mesh.materials)
        if material and material.use_nodes
        and any(node.type == "BSDF_PRINCIPLED" and node.inputs["Alpha"].is_linked
                for node in material.node_tree.nodes)
    }


def trim_faces(mesh, keep):
    work = bmesh.new()
    try:
        work.from_mesh(mesh)
        drop = [face for face in work.faces if face.index not in keep]
        bmesh.ops.delete(work, geom=drop, context="FACES")
        work.to_mesh(mesh)
    finally:
        work.free()
    mesh.update()


def retained_cards(mesh, masked, ratio):
    """Keep whole connected cutouts, sampled across the plant's volume."""
    by_material = defaultdict(list)
    work = bmesh.new()
    try:
        work.from_mesh(mesh)
        visited = set()
        for face in work.faces:
            slot = face.material_index
            if slot not in masked or face in visited:
                continue
            visited.add(face)
            stack, island = [face], []
            while stack:
                member = stack.pop()
                island.append(member)
                for edge in member.edges:
                    for neighbor in edge.link_faces:
                        if neighbor.material_index == slot and neighbor not in visited:
                            visited.add(neighbor)
                            stack.append(neighbor)
            center = sum((f.calc_center_median() for f in island), face.calc_center_median()*0)
            by_material[slot].append((center/len(island), tuple(f.index for f in island)))
    finally:
        work.free()

    retained = set()
    for cards in by_material.values():
        # Height bands retain coverage in the lower branches and in the crown.
        low = min(center.z for center, _ in cards)
        span = max(center.z for center, _ in cards)-low
        cards.sort(key=lambda item: (int(12*(item[0].z-low)/max(span, 1e-6)),
                                     item[0].x, item[0].y, item[0].z, item[1][0]))
        count = min(len(cards), max(1, round(len(cards)*ratio)))
        indices = {int((i+.5)*len(cards)/count) for i in range(count)}
        if count >= 8:
            # Keep the foliage that sets the outer silhouette.
            for axis in range(3):
                indices.add(min(range(len(cards)), key=lambda i: cards[i][0][axis]))
                indices.add(max(range(len(cards)), key=lambda i: cards[i][0][axis]))
        for index in indices:
            retained.update(cards[index][1])
    return retained


def select_only(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def copy_for_lod(source, name):
    obj = source.copy()
    obj.data = source.data.copy()
    obj.name = name
    bpy.context.collection.objects.link(obj)
    return obj


def decimate(obj, ratio):
    select_only(obj)
    modifier = obj.modifiers.new("Plant LOD simplification", "DECIMATE")
    modifier.ratio = ratio
    modifier.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def simplify(source, name, ratio, card_count):
    if card_count is not None:
        # Woodland grass profiles are three independent crossed quads.
        lod = copy_for_lod(source, name)
        trim_faces(lod.data, set(range(card_count)))
        return lod

    mesh = source.data
    masked = cutout_materials(mesh)
    supports = {i for i, material in enumerate(mesh.materials)
                if material and material.name.casefold().split()[-1]
                in {"bark", "stem", "stems", "canes", "rachis"}}
    skeleton, detail = set(), set()
    for face in mesh.polygons:
        if face.material_index in masked:
            continue
        group = skeleton if face.material_index in supports else detail
        group.add(face.index)

    # More cutouts and stem segments keep the far silhouette recognizable.
    pieces = (
        (retained_cards(mesh, masked, .29+.76*ratio) if masked else set(), None),
        (skeleton, .34+.66*ratio),
        (detail, ratio),
    )
    objects = []
    for indices, reduction in pieces:
        if not indices:
            continue
        obj = copy_for_lod(source, name if not objects else f"{name} part")
        if len(indices) < len(mesh.polygons):
            trim_faces(obj.data, indices)
        if reduction is not None:
            decimate(obj, reduction)
        objects.append(obj)
    lod = objects[0]
    if len(objects) > 1:
        orphaned = [obj.data for obj in objects[1:]]
        select_only(lod)
        for obj in objects[1:]:
            obj.select_set(True)
        bpy.ops.object.join()
        for data in orphaned:
            if data.users == 0:
                bpy.data.meshes.remove(data)
    return lod


def export_lods(source, base_file, *, grass_cards=False):
    """Keep the base asset and export two cheaper meshes at the same origin."""
    levels = [{"level": 0, "file": base_file.name, "triangles": triangles(source.data)}]
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    try:
        for level, ratio in enumerate(LEVEL_RATIOS, 1):
            output = base_file.with_name(f"{base_file.stem}-lod{level}.glb")
            lod = simplify(source, output.stem, ratio, 3-level if grass_cards else None)
            data = lod.data
            try:
                data.validate(clean_customdata=False)
                count = triangles(data)
                if not 0 < count < levels[-1]["triangles"]:
                    raise ValueError(f"{source.name}: LOD {level} has {count} triangles after "
                                     f"LOD {level-1} had {levels[-1]['triangles']}")
                select_only(lod)
                lod["lod_level"] = level
                lod["lod_source"] = base_file.name
                bpy.ops.export_scene.gltf(filepath=str(output), use_selection=True,
                                          export_format="GLB", export_tangents=True,
                                          export_extras=True, export_animations=False)
                levels.append({"level": level, "file": output.name, "triangles": count})
            finally:
                bpy.data.objects.remove(lod, do_unlink=True)
                if data.users == 0:
                    bpy.data.meshes.remove(data)
    finally:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active

    manifest = base_file.with_name(f"{base_file.stem}.lods.json")
    manifest.write_text(json.dumps({"levels": levels}, indent=2)+"\n", encoding="utf-8")
    print(f"{source.name} LOD triangles: {[level['triangles'] for level in levels]}", flush=True)
