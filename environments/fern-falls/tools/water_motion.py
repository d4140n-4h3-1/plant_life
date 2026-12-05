"""Bake collision-aware waterfall spray for Blender playback."""
from random import Random

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def add_water_body(surface, columns, back_at, *, open_upstream=False):
    """Close a continuous water ribbon on its back and sides."""
    mesh = surface.data
    stride = columns+1
    front = [vert.co.copy() for vert in mesh.vertices]
    faces = [tuple(poly.vertices) for poly in mesh.polygons]
    count = len(front)
    back = []
    for index, point in enumerate(front):
        row, column = divmod(index, stride)
        before = front[max(column, index-stride)]
        after = front[min(count-stride+column, index+stride)]
        tangent = after-before
        inward = Vector((0, tangent.z, -tangent.y)).normalized()
        back.append(back_at(row, column, point, inward))

    boundary = {}
    for ring in faces:
        for a, b in zip(ring, ring[1:]+ring[:1]):
            if (b, a) in boundary:
                del boundary[b, a]
            else:
                boundary[a, b] = None
    back_faces = [tuple(i+count for i in reversed(ring)) for ring in faces]
    walls = [(b, a, a+count, b+count) for a, b in boundary
             if not (open_upstream and min(a, b) >= count-stride)]
    mesh.clear_geometry()
    mesh.from_pydata(front+back, [], faces+back_faces+walls)
    for polygon in mesh.polygons:
        polygon.use_smooth = polygon.index < len(faces)*2
    mesh.update()
    return count


def collider_tree(objects):
    vertices, faces = [], []
    for obj in objects:
        offset = len(vertices)
        vertices.extend(obj.matrix_world @ v.co for v in obj.data.vertices)
        faces.extend(tuple(offset+i for i in poly.vertices) for poly in obj.data.polygons)
    return BVHTree.FromPolygons(vertices, faces)


def spray_path(position, velocity, gravity, dt, solid, water, rng):
    """Sweep each falling drop against the solid meshes and water surface."""
    samples = [position.copy()]
    hits = []
    for _ in range(144):
        shift = velocity*dt + gravity*(.5*dt*dt)
        direction = shift.normalized()
        collision = None
        for tree, liquid in ((solid, False), (water, True)):
            point, normal, _, distance = tree.ray_cast(position, direction, shift.length)
            if point is not None and (collision is None or distance < collision[0]):
                collision = distance, point, normal, liquid
        if collision is None:
            position += shift
            velocity += gravity*dt
            samples.append(position.copy())
            continue
        distance, point, normal, liquid = collision
        if normal.dot(direction) > 0:
            normal.negate()
        position = point + normal*.012
        samples.append(position.copy())
        hits.append(liquid)
        if len(hits) >= 2:
            break
        incoming = velocity + gravity*(dt*distance/max(shift.length, 1e-8))
        normal_speed = -incoming.dot(normal)
        tangent = incoming + normal*normal_speed
        restitution = .30 if liquid else .20
        splash = Vector((rng.uniform(-.8,.8), rng.uniform(-.65,.65), 0))
        splash -= normal*splash.dot(normal)
        velocity = tangent*.45 + normal*min(3.4, normal_speed*restitution) + splash
    return samples, hits


def bake_collision_spray(sources, river, solids, gravity_m_s2, material, seed):
    """Simulate against the current meshes once, then save looping keyframes."""
    bpy.context.view_layer.update()
    solid, water = collider_tree(solids), collider_tree((river,))
    rng = Random(seed ^ 3841)
    scene = bpy.context.scene
    fps = scene.render.fps/scene.render.fps_base
    dt = .5/fps
    gravity = Vector((0, 0, -gravity_m_s2))
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    source = bpy.context.object
    mesh = source.data
    mesh.name = "Water spray droplet"
    mesh.materials.append(material)
    bpy.data.objects.remove(source, do_unlink=True)
    group = bpy.data.collections.new("Collision-baked waterfall spray")
    scene.collection.children.link(group)
    counts = [0, 0]
    for _ in range(156):
        lip, launch_speed = rng.choice(sources)
        start = Vector(lip)+Vector((rng.uniform(-.07,.07), -.027, rng.uniform(.02,.12)))
        # Slower drops shed from the back of the curtain can hit the ledge.
        speed = launch_speed*(rng.uniform(.40, .60) if rng.random() < .16 else rng.uniform(.87, 1.10))
        velocity = Vector((rng.uniform(-.44,.49), -speed, rng.uniform(-.25,.12)))
        samples, hits = spray_path(start, velocity, gravity, dt, solid, water, rng)
        for liquid in hits:
            counts[int(liquid)] += 1
        drop = bpy.data.objects.new("Water spray", mesh)
        group.objects.link(drop)
        radius = rng.uniform(.011, .029)
        phase = rng.uniform(0, (len(samples)-1)*.5)
        for i, point in enumerate(samples):
            frame = 1-phase+i*.5
            drop.location = point
            drop.keyframe_insert(data_path="location", frame=frame)
        last = len(samples)-1
        fade = min(3, last//2)
        for index in sorted({0, fade, last-fade, last}):
            size = radius if 0 < index < last else 0
            drop.scale = (size, size, size*1.25)
            drop.keyframe_insert(data_path="scale", frame=1-phase+index*.5)
        for curve in drop.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
            curve.modifiers.new("CYCLES")
    group["solid_contacts"] = counts[0]
    group["water_contacts"] = counts[1]
    return group
