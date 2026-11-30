"""Low-poly submerged plants for the gravel margins of Fern River."""
from math import cos, pi, sin
from random import Random

import bpy
from mathutils import Vector


def make_prototype(name, rng, crowfoot):
    vertices, faces = [], []

    def blade(root, tip, width, side, segments):
        # Twist the blade slightly and taper it to the tip.
        first = len(vertices)
        for i in range(segments+1):
            t = i/segments
            center = root.lerp(tip, t)
            center.z += .15*(tip-root).length*sin(pi*t)
            span = width*(.08+.92*sin(pi*t)**.65)*(1-.90*t*t)
            vertices.extend((center-side*span, center+side*span))
        for i in range(segments):
            a = first+2*i
            faces.append((a, a+1, a+3, a+2))

    for stem in range(5 if crowfoot else 4):
        angle = rng.uniform(0, 2*pi)
        axis = Vector((cos(angle), sin(angle), 0))
        side = Vector((-axis.y, axis.x, .25)).normalized()
        base = axis*rng.uniform(.018, .09)
        height = rng.uniform(.23, .48) if crowfoot else rng.uniform(.46, .76)
        tip = base + Vector((height*rng.uniform(.4,.70), 0, height))
        tip += axis*rng.uniform(.08,.16)
        blade(base, tip, .006, side, 4)
        # Crowfoot has finely divided fans. Pondweed has long, alternating leaves.
        for leaf in range(4 if crowfoot else 5):
            root = base.lerp(tip, .25+.16*leaf)
            root.z += .15*(tip-base).length*sin(pi*(.25+.16*leaf))
            direction = axis if leaf % 2 == 0 else -axis
            for branch in (-1, 0, 1) if crowfoot else (0,):
                end = root + direction*(.082 if crowfoot else rng.uniform(.11,.23))
                end += side*branch*.039 + Vector((.075, 0, .045+abs(branch)*.022))
                blade(root, end, .005 if crowfoot else .024, side if branch == 0 else axis, 3)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    return mesh


def populate_river_plants(bed_height, bank, width, fall_x, water_z, seed=0):
    rng = Random(seed ^ 6418)
    group = bpy.data.collections.new("Submerged river vegetation")
    bpy.context.scene.collection.children.link(group)
    species = (
        ("River water-crowfoot", True, (.074, .18, .035), .18, .72),
        ("Willow pondweed", False, (.10, .23, .045), .53, 1.38),
    )
    for name, crowfoot, color, min_depth, max_depth in species:
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*color, 1)
        material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*color, 1)
        shader.inputs["Roughness"].default_value = .55
        variants = [make_prototype(name, rng, crowfoot) for _ in range(3)]
        heights = [max(vertex.co.z for vertex in mesh.vertices) for mesh in variants]
        for mesh in variants:
            mesh.materials.append(material)
        for _ in range(55):
            center_x = rng.uniform(-36, 36)
            center_fraction = rng.choice((.07, .13, .88, .94))
            for _ in range(rng.randint(3, 6)):
                x = center_x+rng.uniform(-1.1, 1.1)
                fraction = center_fraction+rng.uniform(-.023, .023)
                y = bank(x)-width(x)*fraction
                z = bed_height(x, y)
                depth = water_z-z
                if not min_depth <= depth <= max_depth or (abs(x-fall_x) < 4 and fraction < .40):
                    continue
                index = rng.randrange(len(variants))
                size = min(rng.uniform(.70, 1.28), (depth-.045)/heights[index])
                if size < .25:
                    continue
                obj = bpy.data.objects.new(name, variants[index])
                group.objects.link(obj)
                obj.location = (x, y, z-.012)
                obj.scale = (size, size, size)
                obj.rotation_euler.z = rng.uniform(-.47, .47)
    return group
