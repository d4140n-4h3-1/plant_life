"""Find terrain depressions and bake water up to each lowest spill point."""
from collections import Counter
from heapq import heapify, heappop, heappush
from math import inf

import bpy

MIN_POOL_DEPTH = .025


def spill_heights(heights, triangles, drains):
    """Find the lowest path from each vertex to a drain or terrain boundary."""
    edges = Counter()
    for a, b, c in triangles:
        edges.update((tuple(sorted(pair)) for pair in ((a,b), (b,c), (c,a))))
    neighbors = [set() for _ in heights]
    for (a, b), uses in edges.items():
        neighbors[a].add(b)
        neighbors[b].add(a)
        if uses == 1:
            drains.update((a, b))
    levels = [inf]*len(heights)
    queue = [(heights[i], i) for i in drains]
    heapify(queue)
    for level, index in queue:
        levels[index] = level
    while queue:
        level, index = heappop(queue)
        if level != levels[index]:
            continue
        for adjacent in neighbors[index]:
            spill = max(level, heights[adjacent])
            if spill < levels[adjacent]:
                levels[adjacent] = spill
                heappush(queue, (spill, adjacent))
    return levels


def add_terrain_pools(terrain, drains_at, water, name):
    mesh = terrain.data
    mesh.calc_loop_triangles()
    triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
    coordinates = [v.co for v in mesh.vertices]
    heights = [v.z for v in coordinates]
    drains = {i for i, v in enumerate(coordinates) if drains_at(v.x, v.y)}
    levels = spill_heights(heights, triangles, drains)
    retained_levels = {level for level, height in zip(levels, heights) if level-height >= MIN_POOL_DEPTH}
    points, faces, indices = [], [], {}
    for triangle in triangles:
        candidates = {levels[i] for i in triangle
                      if levels[i] in retained_levels and levels[i]-heights[i] > .0001}
        for level in sorted(candidates):
            polygon = []
            for a, b in zip(triangle, triangle[1:]+triangle[:1]):
                above_a, above_b = heights[a] >= level, heights[b] >= level
                if not above_a:
                    polygon.append(coordinates[a])
                if above_a != above_b:
                    factor = (level-heights[a])/(heights[b]-heights[a])
                    polygon.append(coordinates[a].lerp(coordinates[b], factor))
            face = []
            for point in polygon:
                key = (round(point.x, 5), round(point.y, 5), round(level, 5))
                if key not in indices:
                    indices[key] = len(points)
                    points.append((point.x, point.y, level+.002))
                if indices[key] not in face:
                    face.append(indices[key])
            if len(face) >= 3:
                faces.append(face)
    if not faces:
        return None
    surface = bpy.data.meshes.new(name)
    surface.from_pydata(points, [], faces)
    surface.materials.append(water)
    surface.update()
    obj = bpy.data.objects.new(name, surface)
    bpy.context.collection.objects.link(obj)
    obj["pool_fill"] = "lowest terrain spill elevation"
    return obj
