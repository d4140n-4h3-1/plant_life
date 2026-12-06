"""Generate exportable wind ripple normals for the broad lower river."""
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np

from build_pine import write_png

TILE_METERS = 14.0


def ripple_normals(seed):
    size = 512
    y, x = np.mgrid[:size, :size] * (2*np.pi/size)
    rng = np.random.default_rng(seed % 2**64)
    height = np.zeros((size, size))
    # Dominant wind crests are long across the river. A second, weaker set
    # crosses them so reflected light breaks into irregular groups.
    for frequencies, amplitude in (((3, 7, 11, 15), .045), ((18, 24, 32, 44), .010)):
        for frequency in frequencies:
            for _ in range(4):
                across = rng.integers(-max(2, frequency//3), max(3, frequency//3+1))
                phase = rng.uniform(0, 2*np.pi)
                modulation = .72+.28*np.sin(2*x-y+rng.uniform(0, 2*np.pi))
                height += amplitude*modulation*np.sin(frequency*x+across*y+phase)/(4+frequency*.15)
    spacing = 2*TILE_METERS/size
    dx = (np.roll(height, -1, axis=1)-np.roll(height, 1, axis=1))/spacing
    dy = (np.roll(height, -1, axis=0)-np.roll(height, 1, axis=0))/spacing
    normal = np.stack((-dx, -dy, np.ones_like(height)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    return normal[::-1]*.5+.5


def add_open_water_ripples(river, seed):
    """Bake a repeatable tangent-space normal map into Blender and glTF."""
    material = river.data.materials[0]
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = .105
    shader.inputs["Specular IOR Level"].default_value = .62
    # Keep the grazing sheen tied to the wind ripples on both reflection lobes.
    shader.inputs["Coat Weight"].default_value = .40
    shader.inputs["Coat Roughness"].default_value = .08
    shader.inputs["Coat IOR"].default_value = 1.333
    uv = river.data.uv_layers.new(name="Wind ripple UV")
    uv.active_render = True
    for loop in river.data.loops:
        point = river.data.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (point.x/TILE_METERS, point.y/TILE_METERS)

    with TemporaryDirectory(prefix="fern-open-water-") as folder:
        path = Path(folder)/"fern-river-wind-ripples.png"
        write_png(path, ripple_normals(seed))
        image = bpy.data.images.load(str(path))
        image.colorspace_settings.name = "Non-Color"
        image.pack()
        image.filepath = "//"+path.name

    texture = nodes.new("ShaderNodeTexImage")
    texture.name = "Open water ripple texture"
    texture.image = image
    normal = nodes.new("ShaderNodeNormalMap")
    normal.uv_map = uv.name
    normal.inputs["Strength"].default_value = 1.25
    links.new(texture.outputs["Color"], normal.inputs["Color"])
    links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    links.new(normal.outputs["Normal"], shader.inputs["Coat Normal"])


def animate_open_water(river):
    """Advect Blender's ripple preview after exporting the static GLB."""
    material = river.data.materials[0]
    nodes, links = material.node_tree.nodes, material.node_tree.links
    coordinates = nodes.new("ShaderNodeUVMap")
    coordinates.uv_map = river.data.uv_layers.active.name
    offset = nodes.new("ShaderNodeVectorMath")
    offset.operation = "ADD"
    offset.inputs[1].driver_add("default_value", 0).driver.expression = "-frame*0.0016"
    offset.inputs[1].driver_add("default_value", 1).driver.expression = "frame*0.00031"
    links.new(coordinates.outputs["UV"], offset.inputs[0])
    links.new(offset.outputs["Vector"], nodes["Open water ripple texture"].inputs["Vector"])
