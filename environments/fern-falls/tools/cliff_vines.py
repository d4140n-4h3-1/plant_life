"""Seeded rock-clinging vines for the Fern Falls bluff."""
from math import cos, pi, sin
from random import Random

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def add_cliff_vines(cliffs, bank, minimum_height, seed):
    rng = Random(seed ^ 0x17A3)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    surfaces = [BVHTree.FromObject(obj, deps) for obj in cliffs]
    points, faces, slots = [], [], []

    def face(geometry, slot):
        faces.append(geometry)
        slots.append(slot)

    def contact(x, z):
        origin = (x, bank(x)-5, z)
        hits = [surface.ray_cast(origin, (0, 1, 0), 8)[0] for surface in surfaces]
        return min((hit for hit in hits if hit is not None), key=lambda hit: hit.y, default=None)

    def leaf(center, length, direction):
        # A raised midrib helps the leaf catch light from the river.
        forward = Vector((.70*direction, -.26, -.57)).normalized()*length
        wide = Vector((forward.z, -.12*length, -forward.x))*.62
        base = len(points)
        points.extend((center, center+.40*forward+wide, center+forward,
                       center+.40*forward-wide, center+.43*forward+Vector((0, -.025, 0))))
        for edge in range(4):
            face((base+edge, base+(edge+1)%4, base+4), rng.choice((1, 1, 2)))

    # Offset groups from exposed fissures on either side of the wet waterfall slot.
    anchors = (-21.7, -15.2, -10.5, -7.1, -5.1, 5.0, 7.0, 10.0, 13.6, 18.0, 24.5, 29.0)
    for anchor in anchors:
        for strand in range(rng.randint(6, 10)):
            x0 = anchor+rng.uniform(-.57, .57)
            phase = rng.uniform(0, 2*pi)
            length = rng.uniform(1.05, 3.5)
            start = rng.uniform(5.8, 8.7)
            previous = None
            for index in range(36):
                distance = length*index/35
                z = start-distance
                if z < minimum_height:
                    break
                x = x0 + .14*sin(phase+distance*1.9) + .065*sin(phase*3+distance*5)
                hit = contact(x, z)
                if hit is None:
                    if previous is not None:
                        break
                    continue
                center = hit+Vector((0, -.11-.07*sin(distance*1.8+phase)**2, 0))
                base = len(points)
                radius = .026-.017*index/35
                for side in range(4):
                    angle = side*pi/2
                    points.append(center+Vector((cos(angle)*radius, sin(angle)*radius, 0)))
                if previous is not None:
                    for side in range(4):
                        end = (side+1)%4
                        face((previous+side, previous+end, base+end, base+side), 0)
                previous = base
                if index % 2 == 1:
                    direction = (-1)**(index//2+strand)
                    length_scale = 1-.35*index/35
                    leaf(center, rng.uniform(.16, .31)*length_scale, direction)
                    if rng.random() < .62:
                        leaf(center+Vector((0, -.045, .012)),
                             rng.uniform(.13, .23)*length_scale, -direction)

    mesh = bpy.data.meshes.new("Climbing stems and leaves")
    mesh.from_pydata(points, [], faces)
    for name, color in (("Vine stems", (.055, .031, .014)),
                        ("Cliff vine leaves", (.065, .165, .029)),
                        ("Young vine leaves", (.14, .25, .045))):
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*color, 1)
        material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = material.diffuse_color
        shader.inputs["Roughness"].default_value = .62
        mesh.materials.append(material)
    for polygon, slot in zip(mesh.polygons, slots):
        polygon.material_index = slot
    mesh.update()
    vines = bpy.data.objects.new("Cliff vines", mesh)
    bpy.context.collection.objects.link(vines)
    return vines
