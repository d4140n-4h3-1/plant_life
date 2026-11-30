"""Extract a level, connected river surface from its triangulated bed."""
from collections import deque

import bpy


def add_river_surface(bed, level, in_channel, material):
    mesh = bed.data
    mesh.calc_loop_triangles()
    coordinates = [v.co for v in mesh.vertices]
    wet = [point.z < level for point in coordinates]
    # Follow wet edges from the main channel. Isolated hollows use the pool fill.
    neighbors = [[] for _ in coordinates]
    triangles = [tuple(triangle.vertices) for triangle in mesh.loop_triangles]
    for a, b, c in triangles:
        for start, end in ((a, b), (b, c), (c, a)):
            if wet[start] and wet[end]:
                neighbors[start].append(end)
                neighbors[end].append(start)
    connected = {i for i, point in enumerate(coordinates)
                 if wet[i] and in_channel(point.x, point.y)}
    queue = deque(connected)
    while queue:
        for neighbor in neighbors[queue.popleft()]:
            if neighbor not in connected:
                connected.add(neighbor)
                queue.append(neighbor)

    points, faces, depths, vertex_cache = [], [], [], {}

    def surface_vertex(key, point, depth):
        if key not in vertex_cache:
            vertex_cache[key] = len(points)
            points.append((point.x, point.y, level))
            depths.append(depth)
        return vertex_cache[key]

    for triangle in triangles:
        if not any(i in connected for i in triangle):
            continue
        polygon = []
        for a, b in zip(triangle, triangle[1:]+triangle[:1]):
            point_a, point_b = coordinates[a], coordinates[b]
            if a in connected:
                polygon.append(surface_vertex((a, a), point_a, level-point_a.z))
            if wet[a] != wet[b]:
                if point_b.z == level:
                    edge, boundary = (b, b), point_b
                elif point_a.z == level:
                    edge, boundary = (a, a), point_a
                else:
                    edge = (min(a,b), max(a,b))
                    fraction = (level-point_a.z)/(point_b.z-point_a.z)
                    boundary = point_a.lerp(point_b, fraction)
                index = surface_vertex(edge, boundary, 0)
                if index not in polygon:
                    polygon.append(index)
        if len(polygon) >= 3:
            faces.append(polygon)

    surface = bpy.data.meshes.new("Fern River bed-clipped surface")
    surface.from_pydata(points, [], faces)
    surface.materials.append(material)
    surface.update()
    river = bpy.data.objects.new("Fern River", surface)
    bpy.context.collection.objects.link(river)
    depth_field = surface.attributes.new(name="_WATER_DEPTH", type="FLOAT", domain="POINT")
    for sample, depth in zip(depth_field.data, depths):
        sample.value = depth
    return river, depths



def section_shores(sample_bed, center, nominal_width, level):
    """Find the first rise above water on each side of the main channel."""
    shores = []
    for direction in (-1, 1):
        wet = center
        for step in range(1, 65):
            dry = center + direction*step*.23
            height = sample_bed(dry)
            if height is None or height >= level:
                break
            wet = dry
        else:
            shores.append(center + direction*nominal_width*.5)
            continue
        for _ in range(10):
            middle = (wet+dry)*.5
            height = sample_bed(middle)
            if height is not None and height < level:
                wet = middle
            else:
                dry = middle
        shores.append((wet+dry)*.5)
    return tuple(shores)
