"""Blender 組景與渲染。只照 Part 清單建模，不做任何位置判斷。"""
import bpy
import numpy as np
from mathutils import Matrix

W, H = 1280, 720


def _rgba(hexcol):
    c = np.array([int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return (*np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4), 1.0)   # sRGB -> linear


def _material(hexcol):
    mat = bpy.data.materials.get(hexcol)
    if mat is None:
        mat = bpy.data.materials.new(hexcol)
        mat.use_nodes = True
        b = mat.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = _rgba(hexcol)
        b.inputs["Roughness"].default_value = 0.85
    return mat


def _primitive(part):
    m, s = bpy.ops.mesh, part.size
    if part.shape == "box":
        m.primitive_cube_add(size=1)
        scale = s
    elif part.shape == "sphere":
        m.primitive_uv_sphere_add(radius=0.5, segments=32, ring_count=16)
        scale = s
    elif part.shape == "cylinder":
        m.primitive_cylinder_add(radius=0.5, depth=1, vertices=32)
        scale = s
    elif part.shape == "cone":
        m.primitive_cone_add(radius1=0.5, radius2=0.15, depth=1, vertices=32)
        scale = s
    elif part.shape == "capsule":
        m.primitive_uv_sphere_add(radius=s[0] / 2, segments=24, ring_count=12)
        for v in bpy.context.object.data.vertices:      # 把球從中間拉開成膠囊
            if abs(v.co.z) > 1e-4:
                v.co.z += np.sign(v.co.z) * (s[2] - s[0]) / 2
        scale = np.ones(3)
    else:
        raise ValueError(f"未知形狀 {part.shape}")
    ob = bpy.context.object
    ob.data.transform(Matrix.Diagonal((*scale, 1.0)))
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = part.rot, part.center
    ob.matrix_world = Matrix(M.tolist())
    ob.name = f"{part.owner}.{part.name}"
    ob.data.materials.append(_material(part.color))
    if part.pass_light:
        ob.visible_shadow = ob.visible_diffuse = ob.visible_glossy = False
    if part.shape == "box":
        if part.owner != "set":
            b = ob.modifiers.new("bevel", "BEVEL")
            b.width, b.segments = min(0.03, float(s.min()) * 0.3), 3
    else:
        bpy.ops.object.shade_smooth_by_angle()


def _depth_material(near, far):
    """近白遠黑的深度材質。用 1/距離 對應灰階（ControlNet depth 慣例），前景有層次且牆面仍可見。"""
    mat = bpy.data.materials.new("depth")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    cam = nt.nodes.new("ShaderNodeCameraData")
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "DIVIDE"
    inv.inputs[0].default_value = 1.0
    rng = nt.nodes.new("ShaderNodeMapRange")
    for k, v in (("From Min", 1 / far), ("From Max", 1 / near), ("To Min", 0.0), ("To Max", 1.0)):
        rng.inputs[k].default_value = v
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(cam.outputs["View Z Depth"], inv.inputs[1])
    nt.links.new(inv.outputs["Value"], rng.inputs["Value"])
    nt.links.new(rng.outputs["Result"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def render(ents, cams, out_dir, samples=16, depth=True, name="scene", only=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.image_settings.file_format = "PNG"
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    sc.world = world
    bg = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.75, 0.82, 0.9, 1)
    for e in ents.values():
        for p in e.parts:
            _primitive(p)
    bpy.ops.object.light_add(type="SUN", rotation=(np.radians(40), np.radians(-18), 0))
    bpy.context.object.data.energy = 2.2
    bpy.context.object.data.angle = 0.15
    layer = bpy.context.view_layer
    pts = np.vstack([p.corners() for e in ents.values() if e.kind != "set" for p in e.parts])

    for cam in cams:                                          # 每台攝影機都建立；only 只限制要渲染哪些
        data = bpy.data.cameras.new(cam.id)
        data.lens, data.sensor_width, data.clip_start = cam.lens, 36, 0.05
        ob = bpy.data.objects.new(cam.id, data)
        sc.collection.objects.link(ob)
        r, u, f = cam.axes
        M = np.eye(4)
        M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, -f, cam.pos
        ob.matrix_world = Matrix(M.tolist())
        if only and cam.id not in only:
            continue
        sc.camera = ob

        layer.material_override = None
        sc.view_settings.view_transform = "Standard"
        sc.cycles.samples, sc.cycles.use_denoising = samples, True
        bg.inputs["Strength"].default_value = 0.75
        sc.render.image_settings.color_mode, sc.render.image_settings.color_depth = "RGB", "8"
        sc.render.filepath = str(out_dir / f"{cam.id}_clay.png")
        bpy.ops.render.render(write_still=True)

        if not depth:
            continue
        z = cam.project(pts)
        seen = z[(z[:, 2] > 0) & (np.abs(z[:, 0] - 0.5) < 0.5) & (np.abs(z[:, 1] - 0.5) < 0.5), 2]
        down = f - u * 0.5 / (cam.lens / 36 * W / H)          # 畫面下緣的視線
        floor = cam.pos[2] / -down[2] if down[2] < -1e-6 else np.inf   # 下緣看到地板的深度
        layer.material_override = _depth_material(max(0.1, min(seen.min(), floor) * 0.95), 15.0)
        sc.view_settings.view_transform = "Raw"
        sc.cycles.samples, sc.cycles.use_denoising = 4, False
        bg.inputs["Strength"].default_value = 0.0
        sc.render.image_settings.color_mode, sc.render.image_settings.color_depth = "BW", "16"
        sc.render.filepath = str(out_dir / f"{cam.id}_depth.png")
        bpy.ops.render.render(write_still=True)
    layer.material_override = None
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / f"{name}.blend"))
