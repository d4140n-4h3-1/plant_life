"""Build wild garlic and water mint clumps for the herb catalog."""
from math import cos, sin, tau
from random import Random

import numpy as np
from mathutils import Vector

from build_birch_heather import ASSETS, UP, BranchMesh, bark_swatch_maps, finish, main, stem_maps
from build_wildflowers import blade, ground_stem, leaves, petalled_flower


def garlic_clump(tree, rng):
    for index in range(15):
        angle = index*2.39996 + rng.uniform(-.20, .20)
        ray = Vector((cos(angle), sin(angle), 0))
        base = ray*rng.uniform(.012, .105)
        rise = rng.uniform(.035, .12)
        root = base + ray*.026 + UP*rise
        ground_stem(tree, (base, base.lerp(root, .5), root), (.0025, .0019))
        blade(tree, root, ray+UP*rng.uniform(.28, 1.15), rng.uniform(.14, .24),
              rng.uniform(.044, .074), rng.uniform(-.34, .34))

    for index in range(5):
        angle = index*2.39996
        ray = Vector((cos(angle), sin(angle), 0))
        base = ray*rng.uniform(.019, .092)
        height = rng.uniform(.24, .38)
        crown = base + ray*.04 + UP*height
        ground_stem(tree, (base, base+ray*.012+UP*height*.53, crown), (.0029, .0018))
        for flower in range(rng.randint(8, 12)):
            angle = flower*2.39996
            outward = Vector((cos(angle), sin(angle), 0))
            direction = outward + UP*rng.uniform(.35, 2.5)
            tip = crown + direction.normalized()*rng.uniform(.025, .053)
            tree.shoot((crown, tip), (.00065,), 4, .5)
            petalled_flower(tree, tip, direction, rng.uniform(.009, .014), rng.random()*tau,
                            petals=6)


def mint_clump(tree, rng):
    for index in range(7):
        angle = index*2.39996 + rng.uniform(-.25, .25)
        ray = Vector((cos(angle), sin(angle), 0))
        base = ray*rng.uniform(.016, .104)
        height = rng.uniform(.29, .51)
        lean = rng.uniform(.06, .14)
        levels = (0, .19, .34, .49, .64, .79, .92, 1)
        path = [base + ray*lean*t*t + UP*height*t for t in levels]
        ground_stem(tree, path, (.0046, .0042, .0037, .0031, .0025, .0019, .0014))
        for row, node in enumerate(path[1:6]):
            rotation = angle + row*tau/4
            outward = Vector((cos(rotation), sin(rotation), 0))
            for sign in (-1, 1):
                direction = sign*outward + UP*rng.uniform(.15, .58)
                length = (.102 - row*.011)*rng.uniform(.81, 1.17)
                leaf_root = node + direction*.010
                tree.shoot((node, leaf_root), (.0012,), 4, .4)
                blade(tree, leaf_root, direction, length, length*.60, rng.uniform(-.33, .33))
        for center, radius in ((path[-1], .024), (path[-2], .016)):
            for bloom in range(21):
                bearing = bloom*2.39996
                z = -.50 + 1.48*bloom/20
                spread = (1-z*z)**.5
                direction = Vector((spread*cos(bearing), spread*sin(bearing), z))
                tip = center + direction*radius
                tree.shoot((center, tip), (.00060,), 3, .5)
                petalled_flower(tree, tip, direction, rng.uniform(.0045, .0065),
                                rng.random()*tau, petals=4)


def herb_mesh(maps, seed, mint):
    rng = Random((913 if mint else 374) if seed is None else seed)
    tree = BranchMesh()
    if mint:
        mint_clump(tree, rng)
    else:
        garlic_clump(tree, rng)
    slug = "water-mint" if mint else "wild-garlic"
    source = ASSETS / "herbs" / slug / "source"
    leaf_surface, detail, _, _ = bark_swatch_maps(source / "leaf_swatch.png")
    tint, height, roughness, occlusion, relief = leaves(False)
    if not mint:
        # Garlic has smooth margins and a long taper on its lanceolate blade.
        v, u = np.mgrid[:height.shape[0], :height.shape[1]] / (height.shape[0]-1)
        profile = .44*np.sin(np.pi*v)**.89*(.66+.52*v)
        tint[..., 3] = np.clip((profile-abs(u-.5))*150+.5, 0, 1)
    tint[..., :3] = np.clip(leaf_surface*(.74+.44*height[..., None]), 0, 1)
    leaf_maps = (tint, np.clip(height+.19*(detail-.51), 0, 1), roughness, occlusion, relief)
    petals = (*bark_swatch_maps(source / "petal_swatch.png"), .30)
    stalk = stem_maps()
    stalk = (np.clip(stalk[0]*np.array((.72, 1.21, .68)), 0, 1), *stalk[1:])
    return finish(tree, maps, slug.replace("-", " ").title(),
                  (("stems", stalk), ("leaves", leaf_maps), ("petals", petals)),
                  seed, ((.84, 1.16), (.84, 1.16), (.83, 1.19)), smooth_kinds=(0, 2))


def build(mint):
    slug, size = ("water-mint", .54) if mint else ("wild-garlic", .40)
    shots = [(f"{slug}-full", (6, -10, 6), (0, 0, 2.6), 10.8 if mint else 13.4, (580, 690))]
    main(ASSETS / "herbs" / slug, lambda maps, seed: herb_mesh(maps, seed, mint),
         slug.replace("-", " ").title(), shots, (size, size, size), size/7.2, 24)
