"""Build two deciduous woodland trees with procedural bark and foliage."""
from math import cos, exp, pi, sin, tau
from random import Random

from mathutils import Vector

from build_birch_heather import ASSETS, UP, BranchMesh, atlas, bark_swatch_maps, finish, main


def foliage_maps(species, source):
    """Apply the generated leaf surface while preserving the spray cutout."""
    color, height, roughness, occlusion, relief = atlas(species)
    surface, detail, _, _ = bark_swatch_maps(source / "leaf_swatch.png")
    color[..., :3] *= .60 + .86*surface
    height += .18*(detail - .51)*color[..., 3]
    return color, height.clip(0, 1), roughness, occlusion, relief


def tree_mesh(maps, seed, aspen):
    rng = Random((2041 if aspen else 7421) if seed is None else seed)
    tree = BranchMesh()
    height = 14.7 if aspen else 13.4
    radius = .24 if aspen else .47

    def center(level):
        return Vector((.26*sin(tau*level*.8), .18*level*sin(tau*level), height*level))

    levels = (0, .012, .032, .065, .12, .23, .36, .49, .62, .74, .85, .94, .984)
    rings = []
    for level in levels:
        ring = []
        for side in range(16):
            angle = side*tau/16
            root = radius*.86*exp(-height*level*5)*max(0, cos(5*angle+.4))**3
            taper = radius*(1-level)**.82*(1+.07*cos(3*angle+level*9))
            width = taper + root
            ring.append(tree.vertex(center(level) + Vector((width*cos(angle), width*sin(angle), 0))))
        rings.append(ring)
    tree.cap(rings[0], center(0), 0, -.08, reverse=True)
    for lower, upper, a, b in zip(rings, rings[1:], levels, levels[1:]):
        tree.join(lower, upper, a*height*.57, b*height*.57)
    tree.cap(rings[-1], center(1), levels[-1]*height*.57, height*.57)

    for tier in range(11):
        crown_level = tier/10
        branch_count = 3 if aspen or tier > 6 else 4
        trunk_level = (.37 if aspen else .22) + (.55 if aspen else .68)*crown_level
        profile = sin(pi*(.16 + .80*crown_level))**(.74 if aspen else .48)
        for branch in range(branch_count):
            angle = tier*2.39996 + branch*tau/branch_count + rng.uniform(-.30, .30)
            outward = Vector((cos(angle), sin(angle), 0))
            across = UP.cross(outward)
            start = center(trunk_level + rng.uniform(-.021, .021))
            spread = (.35 + profile*(2.45 if aspen else 4.20))*rng.uniform(.76, 1.17)
            rise = spread*rng.uniform(.62, .93) if aspen else spread*rng.uniform(.36, .64)
            width = (.087 if aspen else .195)*(1-.89*crown_level)*rng.uniform(.78, 1.21)
            elbow = start + outward*spread*.41 + UP*rise*.43
            shoulder = start + outward*spread*.77 + UP*rise*.76
            tip = start + outward*spread + across*rng.uniform(-.22, .22) + UP*rise
            tree.shoot((start, elbow, shoulder, tip), (width, width*.57, width*.26), 6, crown_level)
            for lower, upper in ((elbow, shoulder), (shoulder, tip)):
                for position in (.18, .50, .83):
                    joint = lower.lerp(upper, position)
                    for sign in (-1, 1):
                        direction = (outward*rng.uniform(.30, .78)
                                     + across*sign*rng.uniform(.47, .93)
                                     + UP*rng.uniform(.1, .75))
                        length = (.51 + spread*.23)*rng.uniform(.76, 1.20)
                        fork = joint + direction.normalized()*length*.71
                        tree.shoot((joint, fork), (width*.19,), 3, crown_level)
                        tree.spray(joint, direction, length, length*.84, 1.18)
                        tree.spray(joint.lerp(fork, .56), direction+UP*.46,
                                   length*.75, length*.65, 1.01)
    for index in range(8):
        angle = index*2.39996
        tree.spray(center(.88 + index*.014), Vector((cos(angle), sin(angle), .57)),
                   .82, .68, 1.10)

    species = "aspen" if aspen else "beech"
    source = ASSETS / "deciduous" / f"european-{species}" / "source"
    bark = (*bark_swatch_maps(source / "bark_swatch.png"), 1.8)
    return finish(tree, maps, f"European {species}", (("bark", bark),
                  ("leaves", foliage_maps(species, source))),
                  seed, ((.81, 1.19), (.81, 1.19), (.84, 1.16)))


def build(aspen):
    name = "European aspen" if aspen else "European beech"
    slug = name.lower().replace(" ", "-")
    height, width = (15.5, 7.0) if aspen else (14.0, 10.5)
    shots = [(f"{slug}-full", (10, -17, 9), (0, 0, 3.65), 10.2, (620, 760))]
    main(ASSETS / "deciduous" / slug, lambda maps, seed: tree_mesh(maps, seed, aspen),
         name, shots, (width, width, height), height/7.2, 20)
