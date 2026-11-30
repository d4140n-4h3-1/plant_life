"""Participating medium for the Fern River Blender scene."""
import bpy


def add_underwater_volume(river, bed_height):
    """Fill the channel down to its bed with a closed, surface-free volume."""
    surface = river.data
    count = len(surface.vertices)
    top = [(v.co.x, v.co.y, v.co.z-.004) for v in surface.vertices]
    bottom = [(x, y, min(z-.025, bed_height(x, y)-.045)) for x, y, z in top]
    faces = []
    boundary = {}
    for polygon in surface.polygons:
        ring = tuple(polygon.vertices)
        faces.append(ring)
        faces.append(tuple(i+count for i in reversed(ring)))
        for a, b in zip(ring, ring[1:]+ring[:1]):
            if (b, a) in boundary:
                del boundary[b, a]
            else:
                boundary[a, b] = None
    faces.extend((b, a, a+count, b+count) for a, b in boundary)

    mesh = bpy.data.meshes.new("Closed river medium")
    mesh.from_pydata(top+bottom, [], faces)
    mesh.update()
    medium = bpy.data.objects.new("Underwater light attenuation", mesh)
    bpy.context.collection.objects.link(medium)

    material = bpy.data.materials.new("Freshwater absorption and scatter")
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.remove(nodes.get("Principled BSDF"))
    absorption = nodes.new("ShaderNodeVolumeAbsorption")
    absorption.label = "Warm wavelengths fade with travel distance"
    absorption.inputs["Color"].default_value = (.26, .72, .77, 1)
    absorption.inputs["Density"].default_value = .30
    scatter = nodes.new("ShaderNodeVolumeScatter")
    scatter.label = "Suspended sediment"
    scatter.inputs["Color"].default_value = (.51, .67, .59, 1)
    scatter.inputs["Density"].default_value = .11
    scatter.inputs["Anisotropy"].default_value = .58
    volume = nodes.new("ShaderNodeAddShader")
    links.new(absorption.outputs[0], volume.inputs[0])
    links.new(scatter.outputs[0], volume.inputs[1])
    links.new(volume.outputs[0], nodes.get("Material Output").inputs["Volume"])
    mesh.materials.append(material)
    return medium
