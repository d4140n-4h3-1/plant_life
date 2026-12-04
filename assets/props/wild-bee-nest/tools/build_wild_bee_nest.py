"""Build an exposed honeybee nest with open wax cells on both comb faces."""
from math import cos, pi, sin, sqrt, tau
from pathlib import Path
from random import Random
import sys

import numpy as np

from mathutils import Vector

ASSETS = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ASSETS / "tools"))
from build_birch_heather import SIZE, BranchMesh, bark_swatch_maps, finish, main

ASSET = ASSETS / "props" / "wild-bee-nest"
CELL_RADIUS = .0064
CORNERS = tuple((cos(i*tau/6), sin(i*tau/6)) for i in range(6))
NEIGHBORS = ((1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1))


def polygon(tree, vertices, material, reverse=False):
    ordered = vertices[::-1] if reverse else vertices
    for i in range(1, len(ordered)-1):
        face = ordered[0], ordered[i], ordered[i+1]
        uvs = tuple((tree.positions[v].x*5+.5, tree.positions[v].z*5) for v in face)
        tree.face(face, uvs, material)


def comb(tree, rng, x_offset, y_offset, top, width, depth):
    phase = rng.random()*tau
    width *= rng.uniform(.92, 1.08)
    depth *= rng.uniform(.92, 1.08)

    def surface(x):
        return y_offset + .011*sin(18*x+phase) + .004*cos(39*x)

    centers = {}
    limit = int((width+depth)/CELL_RADIUS)
    for q in range(-limit, limit):
        for r in range(-limit, limit):
            x = 1.5*CELL_RADIUS*q
            z = sqrt(3)*CELL_RADIUS*(r+q/2)
            from_top = -z/depth
            bottom = 1 + .075*sin(27*x+phase) + .025*cos(62*x)
            if not -.08 <= from_top < bottom:
                continue
            envelope = sqrt(max(0, 1-abs(from_top/bottom)**3.1))
            envelope *= .89 + .10*sin(2.4*from_top+.38) + .05*cos(38*x+phase)
            if abs(x+.023*sin(2.5*from_top+phase)) < width*envelope:
                centers[q, r] = (x+x_offset, top+z)

    for (q, r), (x, z) in centers.items():
        def ring(scale, thickness, sign):
            vertices = []
            for u, v in CORNERS:
                px = x+u*CELL_RADIUS*scale
                pz = z+v*CELL_RADIUS*scale
                vertices.append(tree.vertex((px, surface(px)+sign*thickness, pz)))
            return vertices

        band = (z-top)/depth + .075*sin(41*x+phase) + .05*cos(67*x+8*z)
        capped = band > -.34 and rng.random() < min(.94, .48 + (band+.34)*1.9)
        half = .008 + .0014*cos(28*x+phase) + .0011*sin(42*z)
        if capped:
            half += rng.uniform(-.0008, .0009)
        front = ring(1, half, -1)
        back = ring(1, half, 1)
        for sign, rim in ((-1, front), (1, back)):
            reverse = sign == 1
            if capped:
                polygon(tree, rim, 2, reverse)
                continue
            lip = ring(.86, half, sign)
            base = ring(.68, .0017, sign)
            for i in range(6):
                j = (i+1) % 6
                polygon(tree, (rim[i], rim[j], lip[j], lip[i]), 1, reverse)
                polygon(tree, (lip[i], lip[j], base[j], base[i]), 1, reverse)
            polygon(tree, base, 3, reverse)

        for i, (dq, dr) in enumerate(NEIGHBORS):
            if (q+dq, r+dr) not in centers:
                j = (i+1) % 6
                polygon(tree, (front[j], front[i], back[i], back[j]), 1)


    # Worker bees stand along the exposed face, with legs tucked against the wax.
    for x, z in rng.sample(list(centers.values()), 12 if y_offset < -.05 else 5):
        bee(tree, Vector((x, surface(x)-.010, z)), rng.uniform(0, tau))


def bee(tree, center, angle):
    along = Vector((cos(angle), 0, sin(angle)))
    across = Vector((-sin(angle), 0, cos(angle)))
    outward = Vector((0, -1, 0))

    def body(start, profile, bands):
        rings = [
            [tree.vertex(center+along*(start+distance)
                         + radius*(across*cos(i*tau/8)+outward*.82*sin(i*tau/8)))
             for i in range(8)]
            for distance, radius in profile
        ]
        tree.cap(rings[0], center+along*(start+profile[0][0]), 0, .1, bands[0], reverse=True)
        for a, b, material in zip(rings, rings[1:], bands):
            tree.join(a, b, 0, 1, material)
        tree.cap(rings[-1], center+along*(start+profile[-1][0]), 0, .1, bands[-1])

    body(-.006, ((0, .0008), (.0012, .0020), (.0025, .00235), (.0037, .00245),
                 (.0049, .00235), (.006, .0016)), (4, 5, 4, 5, 4))
    body(0, ((0, .0016), (.0015, .0025), (.0032, .0022), (.0043, .00155),
             (.0055, .0016), (.0065, .0008)), (4, 4, 4, 5, 5))
    for sign in (-1, 1):
        root = center + along*.0014 + outward*.0019
        wing = (
            root,
            root - along*.0030 + across*sign*.0034 + outward*.0004,
            root - along*.0065 + across*sign*.0029 + outward*.0001,
            root - along*.0059 + across*sign*.0014,
        )
        polygon(tree, tuple(tree.vertex(point) for point in wing), 6, sign == -1)
        # The small antenna and bent legs stay legible in the close-up.
        first = len(tree.kinds)
        tip = center+along*.006+across*sign*.00055
        tree.shoot((tip, tip+along*.0018+across*sign*.0007,
                    tip+along*.0026+across*sign*.0014), (.00017, .00011), 3, 0)
        for along_offset in (-.0013, .0005, .0021):
            start = center + along*along_offset + across*sign*.0015
            elbow = start + across*sign*.0015 - outward*.0004
            tree.shoot((start, elbow, elbow-across*sign*.0005-outward*.0025),
                       (.00022, .00016), 3, 0)
        tree.kinds[first:] = [4]*(len(tree.kinds)-first)


def nest_mesh(maps, seed):
    rng = Random(831 if seed is None else seed)
    tree = BranchMesh()
    path = tuple(Vector(point) for point in (
        (-.38, .04, .420), (-.21, .017, .431), (-.055, -.008, .414),
        (.12, .006, .438), (.26, .049, .470), (.38, .118, .511),
        (.46, .17, .552),
    ))
    tree.shoot(path, (.057, .054, .048, .042, .026, .013), 12, 0)
    tree.cap(list(range(12)), path[0], 0, .022, reverse=True)
    tree.shoot((path[4], Vector((.33, -.025, .52)), Vector((.35, -.072, .59)),
                Vector((.42, -.091, .637))), (.023, .015, .007), 8, .5)
    tree.shoot((path[1], Vector((-.287, .09, .49)), Vector((-.33, .13, .531))),
               (.016, .009), 7, .25)

    sheets = ((-.068, -.069, .392, .163, .266),
              (-.013, -.014, .403, .192, .330),
              (.049, .043, .411, .177, .291),
              (.093, .096, .425, .131, .221))
    for x, y, top, width, depth in sheets:
        comb(tree, rng, x, y, top, width, depth)
        for offset in (-.065, .048):
            start = Vector((x+offset, y, top-.012))
            end = Vector((x+offset+.012, .007, .432))
            first = len(tree.kinds)
            tree.shoot((start, start.lerp(end, .48), end), (.011, .008), 7, 0)
            tree.kinds[first:] = [1]*(len(tree.kinds)-first)

    bark = bark_swatch_maps(ASSETS / "deciduous/english-oak/source/bark_swatch.png")
    wax = bark_swatch_maps(ASSET / "source" / "wax_swatch.png")
    color, height, roughness, occlusion = wax
    def insect_surface(rgb, roughness):
        return (np.broadcast_to(rgb, (SIZE, SIZE, 3)), np.full_like(height, .5),
                np.full_like(height, roughness), np.ones_like(height), 0)

    sources = (("bark", (*bark, 2.7)),
               ("wax", (color, height, roughness*.82, occlusion, .46)),
               ("cappings", (color*.75 + (.24, .20, .14), height, roughness, occlusion, .55)),
               ("cell-bases", (color*(.72, .54, .33), height, roughness, occlusion, .36)),
               ("bee-brown", insect_surface((.17, .09, .047), .76)),
               ("bee-gold", insect_surface((.50, .30, .11), .71)),
               ("bee-wings", insect_surface((.56, .49, .37), .40)))
    # Center the pivot on the comb attachment for hanging placement.
    for point in tree.positions:
        point.z -= .41
    obj = finish(tree, maps, "Wild bee nest", sources, None, (), smooth_kinds=(0, 4, 5))
    if seed is not None:
        obj["plant_seed"] = str(seed)
    return obj


if __name__ == "__main__":
    # The authored pivot hangs at the mounting point, so stage the render without a floor.
    import build_pine

    def render_nest(render_dir, framing, shots, samples):
        scene, camera = build_pine.studio_camera(framing)
        next(obj for obj in scene.objects if obj.name == "Plane").location.z = -10
        scene.cycles.samples = samples
        for name, eye, target, scale, resolution in shots:
            camera.location = Vector(eye)*framing
            build_pine.point_at(camera, Vector(target)*framing)
            camera.data.ortho_scale = scale*framing
            scene.render.resolution_x, scene.render.resolution_y = resolution
            scene.render.filepath = str(render_dir / f"{name}.png")
            build_pine.bpy.ops.render.render(write_still=True)

    build_pine.studio = render_nest
    shots = [
        ("wild-bee-nest-full", (8, -15, 4), (0, 0, -.65), 10.4, (760, 660)),
        ("wild-bee-nest-detail", (1.9, -7, 1.1), (-.54, -.45, -1.06), 2.6, (720, 650)),
    ]
    main(ASSET, nest_mesh, "Wild bee nest", shots, (.84, .26, .57), .74/7.2, 28)
