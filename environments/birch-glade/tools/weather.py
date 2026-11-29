"""Authored surface weather and looping Blender precipitation for Birch Glade."""
from math import cos, sin, tau
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import bpy
import numpy as np
from mathutils import Vector

from build_pine import write_png

PRESETS = ("clear", "rain", "snow")
FULL_SNOW_HOURS = 24.0
DEFAULT_SNOW_HOURS = 12.0
RAIN_CELL_SIZE = .32
SHORE_DIRECTIONS = tuple((cos(i*tau/8), sin(i*tau/8)) for i in range(8))


def crystal_maps():
    """A tile of randomly oriented ice facets amid rougher snow grains."""
    rng = np.random.default_rng(6301)
    size, cells = 512, 112
    y, x = (np.mgrid[:size, :size] + .5) * (cells / size)
    i, j = x.astype(int), y.astype(int)
    seed = rng.uniform(.12, .88, (cells, cells, 2))
    nearest = np.full_like(x, np.inf)
    second = nearest.copy()
    cell_i, cell_j = i.copy(), j.copy()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            a, b = (i+dx) % cells, (j+dy) % cells
            offset = seed[b, a]
            d = (i+dx+offset[..., 0]-x)**2 + (j+dy+offset[..., 1]-y)**2
            better = d < nearest
            second = np.minimum(second, np.maximum(nearest, d))
            nearest = np.minimum(nearest, d)
            cell_i = np.where(better, a, cell_i)
            cell_j = np.where(better, b, cell_j)

    angle = rng.uniform(0, tau, (cells, cells))[cell_j, cell_i]
    slope = rng.uniform(.045, .52, (cells, cells))[cell_j, cell_i]
    facet = np.clip((np.sqrt(second)-np.sqrt(nearest)) / .22, 0, 1)
    xy = slope * (.5 + .5*facet)
    normal = np.stack((xy*np.cos(angle), xy*np.sin(angle), np.sqrt(1-xy**2)), axis=-1)
    ice = (rng.random((cells, cells))[cell_j, cell_i] < .17) * facet
    roughness = .67 + .16*(1-facet) - .55*ice
    orm = np.stack((np.ones_like(roughness), roughness, np.zeros_like(roughness)), axis=-1)
    return normal*.5+.5, orm


def add_crystal_maps(material, uv_name):
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    normal_pixels, orm_pixels = crystal_maps()
    textures = []
    with TemporaryDirectory(prefix="birch-snow-") as scratch:
        for name, pixels in (("snow-crystal-normal", normal_pixels), ("snow-crystal-orm", orm_pixels)):
            path = Path(scratch) / f"{name}.png"
            write_png(path, pixels)
            texture = nodes.new("ShaderNodeTexImage")
            texture.label = name
            texture.image = bpy.data.images.load(str(path))
            texture.image.colorspace_settings.name = "Non-Color"
            texture.image.pack()
            texture.image.filepath = "//" + path.name
            textures.append(texture)

    normal = nodes.new("ShaderNodeNormalMap")
    normal.uv_map = uv_name
    links.new(textures[0].outputs["Color"], normal.inputs["Color"])
    links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    channels = nodes.new("ShaderNodeSeparateColor")
    links.new(textures[1].outputs["Color"], channels.inputs["Color"])
    links.new(channels.outputs["Green"], shader.inputs["Roughness"])
    links.new(channels.outputs["Blue"], shader.inputs["Metallic"])


def snow_cutoff(hours):
    return 1.0 - .98 * (hours / FULL_SNOW_HOURS)


def settled_depth(readiness, thickness, hours):
    fraction = hours / FULL_SNOW_HOURS
    # Taper to the exposed ground at the edge of each young patch.
    edge = (readiness - snow_cutoff(hours)) / (.025 + .16*(1-fraction))
    edge = max(0.0, min(1.0, edge))
    return thickness * fraction * edge*edge*(3-2*edge)


def snow_material(hours):
    material = bpy.data.materials.new("Accumulated snow")
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    tint = nodes.new("ShaderNodeVertexColor")
    tint.layer_name = "Snow coverage"
    cutoff = nodes.new("ShaderNodeMath")
    cutoff.operation = "GREATER_THAN"
    cutoff.inputs[1].default_value = snow_cutoff(hours)
    links.new(tint.outputs["Color"], shader.inputs["Base Color"])
    links.new(tint.outputs["Alpha"], cutoff.inputs[0])
    links.new(cutoff.outputs[0], shader.inputs["Alpha"])
    add_crystal_maps(material, "Snow crystals")
    return material, cutoff.inputs[1]


def cover_mesh(name, positions, faces, readiness, material, tile_size):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(positions, [], faces)
    uv = mesh.uv_layers.new(name="Snow crystals")
    for loop in mesh.loops:
        x, y, _ = positions[loop.vertex_index]
        uv.data[loop.index].uv = (x / tile_size, y / tile_size)
    colors = mesh.color_attributes.new(name="Snow coverage", type="FLOAT_COLOR", domain="POINT")
    for sample, alpha in zip(colors.data, readiness):
        shade = .78 + .20*alpha
        sample.color = (.83*shade, .90*shade, shade, alpha)
    mesh.color_attributes.active_color = colors
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.materials.append(material)
    mesh.update()
    return mesh


def shore_distance(x, y, water_depth, submerged, reach):
    """Estimate distance to the opposite side of the waterline with radial probes."""
    for fraction in (.25, .5, .75, 1.0):
        radius = reach * fraction
        for dx, dy in SHORE_DIRECTIONS:
            if (water_depth(x + radius*dx, y + radius*dy) > .002) != submerged:
                return radius - reach*.125
    return reach


def apply_ground(terrain, mode, water_depth, canopy=(), hours=DEFAULT_SNOW_HOURS):
    """Author the selected snapshot and return the data needed to animate its snowfall."""
    if mode == "clear":
        return None
    source = terrain.data
    if mode == "rain":
        tint = source.color_attributes.get("Trail tint")
        if tint is not None:
            for sample in tint.data:
                red, green, blue, alpha = sample.color
                sample.color = (red*.69, green*.72, blue*.76, alpha)
        return None

    material, cutoff = snow_material(hours)
    readiness, base, depth = [], [], []
    for vertex in source.vertices:
        x, y, z = vertex.co
        water = water_depth(x, y)
        patch = .63 + .21*sin(1.6*x + .6*y + .7*sin(y))
        patch += .14*sin(2.9*y - 1.9*x) + .08*cos(5.2*x + 4.4*y)
        slope = max(0.0, min(1.0, (vertex.normal.z-.48)/.5))
        texture = max(0.0, min(1.0, patch * (.43 + .57*slope)))
        # Use broad, continuous variation so drifts and splash gaps follow the bank.
        shelter = .5 + .30*sin(2.1*x + .9*y) + .20*cos(.8*x - 2.8*y)
        if water > .002:
            shelf_depth = .025 + .038*shelter
            shelf_reach = .12 + .24*shelter
            shore = shore_distance(x, y, water_depth, True, shelf_reach) if water < shelf_depth else shelf_reach
            shelf = (1-shore/shelf_reach) * max(0.0, 1-water/shelf_depth)
            readiness.append(.24*shelf)
            base.append(z + water + .003)
            depth.append(.025*shelf)
        else:
            splash_reach = .43 + .42*(1-shelter)
            distance = shore_distance(x, y, water_depth, False, splash_reach)
            inland = distance / splash_reach
            blend = inland*inland*(3-2*inland)
            dry_readiness = .045 + .94*texture
            wet_readiness = .012 + .18*shelter*texture
            readiness.append(wet_readiness + (dry_readiness - wet_readiness)*blend)
            base.append(z + .012)
            rim = .025 + .07*shelter*slope
            inland_depth = .43 + .04*texture
            depth.append(rim + (inland_depth - rim)*blend)

    positions, faces, opacity, thickness = [], [], [], []
    used = {}
    for polygon in source.polygons:
        if all(readiness[i] == 0.0 for i in polygon.vertices):
            continue
        face = []
        for index in polygon.vertices:
            if index not in used:
                used[index] = len(positions)
                x, y, _ = source.vertices[index].co
                positions.append((x, y, base[index] + settled_depth(readiness[index], depth[index], hours)))
                opacity.append(readiness[index])
                thickness.append(depth[index])
            face.append(used[index])
        faces.append(face)

    mesh = cover_mesh("Forest floor snow", positions, faces, opacity, material, .42)
    cover = bpy.data.objects.new("Forest floor snow", mesh)
    terrain.users_collection[0].objects.link(cover)
    surfaces = [(cover, thickness)]
    bpy.context.view_layer.update()

    # Reuse branch caps for every instance of a source tree mesh.
    branches = {}
    for tree in canopy:
        if tree.data not in branches:
            branches[tree.data] = branch_snow(tree.data, material, hours)
        prototype = branches[tree.data]
        if prototype is None:
            continue
        branch_mesh, buildup = prototype
        obj = bpy.data.objects.new(f"{tree.name} snow", branch_mesh)
        tree.users_collection[0].objects.link(obj)
        obj.matrix_world = tree.matrix_world.copy()
        if branch_mesh.users == 1:
            surfaces.append((obj, buildup))
    return cutoff, surfaces


def branch_snow(source, material, hours):
    wood = {i for i, slot in enumerate(source.materials) if slot and slot.name.endswith(" Bark")}
    positions, faces, readiness, thickness = [], [], [], []
    used = {}
    for face in source.polygons:
        if face.material_index not in wood or face.normal.z < .25:
            continue
        indices = []
        for index in face.vertices:
            if index not in used:
                vertex = source.vertices[index]
                x, y, z = vertex.co
                top = max(0.0, min(1.0, (vertex.normal.z-.22)/.68))
                depth = .035 + .055*top
                used[index] = len(positions)
                alpha = .06 + .82*top
                positions.append((x, y, z+.009 + settled_depth(alpha, depth, hours)))
                readiness.append(alpha)
                thickness.append(depth)
            indices.append(used[index])
        faces.append(indices)
    if not faces:
        return None
    return cover_mesh(f"{source.name} branch snow", positions, faces, readiness, material, .34), thickness


def animate_accumulation(scene, snow, hours):
    """Animate the Blender scene after exporting the static game snapshot."""
    if snow is None:
        return
    cutoff, surfaces = snow
    stages = sorted({0.0, 6.0, 12.0, 18.0, FULL_SNOW_HOURS, hours})
    end_frame = 1 + 6*FULL_SNOW_HOURS
    for stage in (0, FULL_SNOW_HOURS):
        cutoff.default_value = snow_cutoff(stage)
        cutoff.keyframe_insert(data_path="default_value", frame=1+6*stage)
    actions = [cutoff.id_data.animation_data.action]
    for obj, thickness in surfaces:
        alpha = [sample.color[3] for sample in obj.data.color_attributes["Snow coverage"].data]
        for vertex, readiness, depth in zip(obj.data.vertices, alpha, thickness):
            vertex.co.z -= settled_depth(readiness, depth, hours)
        obj.shape_key_add(name="Bare surface")
        for index, stage in enumerate(stages[1:], 1):
            layer = obj.shape_key_add(name=f"{stage:g} hours of snow")
            for vertex, readiness, depth in zip(layer.data, alpha, thickness):
                vertex.co.z += settled_depth(readiness, depth, stage)
            for key_index in range(index-1, min(len(stages), index+2)):
                layer.value = float(key_index == index)
                layer.keyframe_insert(data_path="value", frame=1+6*stages[key_index])
            layer.value = 0.0
        actions.append(obj.data.shape_keys.animation_data.action)
    for action in actions:
        for curve in action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
    scene.frame_end = int(end_frame)
    frame = 1 + 6*hours
    scene.frame_set(int(frame), subframe=frame-int(frame))


def apply_rain_water(waterways, seed):
    """Bake one tile of impact normals for the rain GLB."""
    uv_name = "Rain ripple UV"
    tile_size = 16 * RAIN_CELL_SIZE
    size = 512
    rng = np.random.default_rng(seed % 2**64)
    y, x = (np.mgrid[:size, :size] + .5) * (tile_size / size)
    height = np.zeros_like(x)
    for row in range(16):
        for column in range(16):
            if rng.random() < .32:
                continue
            cx, cy = (np.array((column, row)) + rng.uniform(.16, .84, 2)) * RAIN_CELL_SIZE
            age = rng.uniform(.05, 1)
            dx = (x - cx + tile_size/2) % tile_size - tile_size/2
            dy = (y - cy + tile_size/2) % tile_size - tile_size/2
            radius = np.hypot(dx, dy)
            wave = (radius - .13*age) / .014
            height += .0014 * (1-age) * np.exp(-wave**2) * np.cos(2.5*wave)
    step = 2*tile_size / size
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) / step
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) / step
    normal = np.stack((-dx, -dy, np.ones_like(dx)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)

    with TemporaryDirectory(prefix="birch-rain-") as scratch:
        path = Path(scratch) / "rain-ripple-normal.png"
        write_png(path, normal[::-1]*.5+.5)
        image = bpy.data.images.load(str(path))
        image.colorspace_settings.name = "Non-Color"
        image.pack()
        image.filepath = "//" + path.name

    for water in waterways:
        mesh = water.data
        uv = mesh.uv_layers.new(name=uv_name, do_init=False)
        # Keep flow UV ordering while exporting tangents in the ripple UV basis.
        mesh.uv_layers.active = uv
        uv.active_render = True
        for loop in mesh.loops:
            point = water.matrix_world @ mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (point.x/tile_size, point.y/tile_size)

    material = waterways[0].data.materials[0]
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = .23
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = uv_name
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    normal_map = nodes.new("ShaderNodeNormalMap")
    normal_map.uv_map = uv_name
    links.new(uv.outputs["UV"], texture.inputs["Vector"])
    links.new(texture.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], shader.inputs["Normal"])
    return material


def animate_rain_water(material):
    """Use repeating, independently phased impacts over the existing current."""
    nodes, links = material.node_tree.nodes, material.node_tree.links

    def math(operation, a, b):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, (a, b)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                links.new(value, socket)
        return node.outputs[0]

    # Project onto XY so channel slope and basin height do not skew the rings.
    geometry = nodes.new("ShaderNodeNewGeometry")
    planar = nodes.new("ShaderNodeVectorMath")
    planar.operation = "MULTIPLY"
    planar.inputs[1].default_value = (1, 1, 0)
    links.new(geometry.outputs["Position"], planar.inputs[0])
    cells = nodes.new("ShaderNodeTexVoronoi")
    cells.voronoi_dimensions = "2D"
    cells.inputs["Scale"].default_value = 1/RAIN_CELL_SIZE
    cells.inputs["Randomness"].default_value = .64
    links.new(planar.outputs["Vector"], cells.inputs["Vector"])
    phase = nodes.new("ShaderNodeSeparateColor")
    links.new(cells.outputs["Color"], phase.inputs[0])
    clock = nodes.new("ShaderNodeValue").outputs[0]
    clock.driver_add("default_value").driver.expression = "(frame - 1) / 19"
    age = math("FRACT", math("ADD", clock, phase.outputs["Red"]), 0)
    offset = math("SUBTRACT", cells.outputs["Distance"], math("MULTIPLY", age, .40))
    wave = math("DIVIDE", offset, .044)
    envelope = math("POWER", 2.71828, math("MULTIPLY", math("MULTIPLY", wave, wave), -1))
    ring = math("MULTIPLY", envelope, math("COSINE", math("MULTIPLY", wave, 2.5), 0))
    fade = math("MULTIPLY", math("MINIMUM", math("MULTIPLY", age, 10), 1),
                math("SUBTRACT", 1, age))
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = .0028
    current = next(node for node in nodes if node.type == "BUMP" and node != bump)
    links.new(current.outputs["Normal"], bump.inputs["Normal"])
    links.new(math("MULTIPLY", ring, fade), bump.inputs["Height"])
    links.new(bump.outputs["Normal"], nodes.get("Principled BSDF").inputs["Normal"])


def apply_atmosphere(scene, sun, mode, seed):
    """Change the light and animate two repeating batches of nearby particles."""
    if mode == "clear":
        return
    snow = mode == "snow"
    sun.data.energy *= .49 if snow else .32
    sun.data.angle = .25
    sun.data.color = (.82, .88, 1.0) if snow else (.73, .81, .93)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value *= .86
    rain_or_snow = "Snowflakes" if snow else "Rain streaks"
    rng = Random(seed ^ 0xBE318)
    drift = Vector((1.5, -.50, -8.0) if snow else (1.15, -.45, -8.0))
    horizontal = Vector((1.0, 0.0, 0.0))
    frame_span = 132 if snow else 27
    vertices, faces = [], []
    origin = scene.camera.location
    for _ in range(1300 if snow else 1680):
        point = origin + Vector((rng.uniform(-6, 6), rng.uniform(-3, 13), rng.uniform(-3.5, 4.5)))
        long_axis = drift.normalized() * (rng.uniform(.004, .013) if snow else rng.uniform(.045, .15))
        edge = horizontal * (rng.uniform(.004, .012) if snow else rng.uniform(.0007, .0016))
        start = len(vertices)
        vertices.extend((point - long_axis - edge, point - long_axis + edge,
                         point + long_axis + edge, point + long_axis - edge))
        faces.append((start, start+1, start+2, start+3))
    mesh = bpy.data.meshes.new(rain_or_snow)
    mesh.from_pydata(vertices, [], faces)
    if snow:
        uv = mesh.uv_layers.new(name="Flake UV")
        for face in mesh.polygons:
            for loop, point in zip(face.loop_indices, ((0, 0), (1, 0), (1, 1), (0, 1))):
                uv.data[loop].uv = point
    material = bpy.data.materials.new(rain_or_snow)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    color = (.85, .91, 1.0, 1.0) if snow else (.54, .65, .78, 1.0)
    shader.inputs["Base Color"].default_value = color
    shader.inputs["Emission Color"].default_value = color
    shader.inputs["Emission Strength"].default_value = .30 if snow else .16
    translucent = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = .40
    if snow:
        # Feather the edges of each small flake, including ones close to camera.
        coordinates = nodes.new("ShaderNodeTexCoord")
        distance = nodes.new("ShaderNodeVectorMath")
        distance.operation = "DISTANCE"
        distance.inputs[1].default_value = (.5, .5, 0)
        fade = nodes.new("ShaderNodeMapRange")
        fade.interpolation_type = "SMOOTHSTEP"
        fade.inputs["From Min"].default_value = .15
        fade.inputs["From Max"].default_value = .5
        fade.inputs["To Min"].default_value = .9
        fade.inputs["To Max"].default_value = 0.0
        links.new(coordinates.outputs["UV"], distance.inputs[0])
        links.new(distance.outputs["Value"], fade.inputs["Value"])
        links.new(fade.outputs["Result"], mix.inputs[0])
    links.new(translucent.outputs[0], mix.inputs[1])
    links.new(shader.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], nodes.get("Material Output").inputs["Surface"])
    mesh.materials.append(material)
    group = bpy.data.collections.new("Precipitation")
    scene.collection.children.link(group)
    for layer in range(2):
        obj = bpy.data.objects.new(rain_or_snow, mesh)
        group.objects.link(obj)
        obj.visible_shadow = False
        obj.location = -layer * drift
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location += drift
        obj.keyframe_insert(data_path="location", frame=1+frame_span)
        for curve in obj.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
            curve.modifiers.new("CYCLES")
    scene.frame_set(1)
