"""Blender step: import the textured OBJ, centre and level it, add sun/sky and camera,
save a .blend and render a preview.

Run: blender -b --factory-startup --python blender_setup.py -- model.obj cameras.json out.blend preview.png
cameras.json (optional, may be missing) holds camera centres/up/view vectors from COLMAP
and is used to find which way is up.
"""
import bpy, sys, os, json, math
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
obj_path, cams_path, blend_out, png_out = argv[:4]

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

# --- import ---
if hasattr(bpy.ops.wm, "obj_import"):
    bpy.ops.wm.obj_import(filepath=obj_path, forward_axis='Y', up_axis='Z')
else:
    bpy.ops.import_scene.obj(filepath=obj_path, axis_forward='Y', axis_up='Z')
meshes = [o for o in sc.objects if o.type == 'MESH']
if not meshes:
    sys.exit("No mesh imported")
bpy.ops.object.select_all(action='DESELECT')
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
scan = bpy.context.view_layer.objects.active
scan.name = "Scan"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

# --- level: find "up" from the camera positions ---
up = np.array([0.0, 0.0, 1.0])
cams = []
if os.path.exists(cams_path):
    with open(cams_path) as f:
        cams = json.load(f)
if len(cams) >= 3:
    C = np.array([c["c"] for c in cams])
    ups = np.array([c["up"] for c in cams])
    views = np.array([c["view"] for c in cams])
    mean_up = ups.mean(0)
    mean_view = views.mean(0)
    # cameras usually sit on a rough plane (orbit or drone grid): its normal is "up"
    _, s, vt = np.linalg.svd(C - C.mean(0))
    normal = vt[2]
    planar = s[2] < 0.5 * s[1]
    if planar:
        up = normal
        ref = mean_up if np.linalg.norm(mean_up) > 0.3 else -mean_view
        if np.dot(up, ref) < 0:
            up = -up
    elif np.linalg.norm(mean_up) > 0.3:
        up = mean_up
    up = up / np.linalg.norm(up)
    print("[P3D] up vector:", np.round(up, 3), "planar cameras:", planar)

    rot = Vector(up.tolist()).rotation_difference(Vector((0, 0, 1))).to_matrix().to_4x4()
    scan.data.transform(rot)
else:
    rot = Matrix.Identity(4)

# --- centre on origin, sitting on z=0 ---
vs = np.array([v.co[:] for v in scan.data.vertices])
lo, hi = np.percentile(vs, 1, axis=0), np.percentile(vs, 99, axis=0)  # ignore stray points
centre = (lo + hi) / 2
scan.data.transform(Matrix.Translation(Vector((-centre[0], -centre[1], -lo[2]))))
size = hi - lo
diag = float(np.linalg.norm(size))
print("[P3D] size (scan units):", np.round(size, 3))

# matte look: photogrammetry textures already contain lighting
for m in scan.data.materials:
    if m and m.use_nodes:
        for n in m.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                n.inputs['Roughness'].default_value = 1.0
                for k in ('Specular IOR Level', 'Specular'):
                    if k in n.inputs:
                        n.inputs[k].default_value = 0.0

# --- world + sun ---
world = bpy.data.worlds.new("World"); sc.world = world
world.use_nodes = True
nt = world.node_tree; nt.nodes.clear()
sky = nt.nodes.new('ShaderNodeTexSky'); bg = nt.nodes.new('ShaderNodeBackground')
out = nt.nodes.new('ShaderNodeOutputWorld')
nt.links.new(sky.outputs[0], bg.inputs[0]); nt.links.new(bg.outputs[0], out.inputs[0])
for attr, val in (('sun_elevation', math.radians(40)), ('sun_rotation', math.radians(200))):
    if hasattr(sky, attr):
        setattr(sky, attr, val)
if hasattr(sky, 'sun_disc'):
    sky.sun_disc = False
bg.inputs['Strength'].default_value = 0.3
sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", 'SUN'))
sun.data.energy = 2.5; sun.data.angle = math.radians(3)
sun.rotation_euler = (math.radians(50), 0, math.radians(200))
sc.collection.objects.link(sun)

# --- camera: three-quarter view ---
cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
cam.data.lens = 35
cam.data.clip_start = max(diag / 1000, 0.001); cam.data.clip_end = diag * 50
sc.collection.objects.link(cam); sc.camera = cam
target = Vector((0, 0, size[2] * 0.4))
d = max(diag, 1e-3) * 1.1
cam.location = target + Vector((d * 0.65, -d * 0.75, d * 0.45))
cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
tgt = bpy.data.objects.new("CameraTarget", None); tgt.location = target
sc.collection.objects.link(tgt)
c = cam.constraints.new('TRACK_TO'); c.target = tgt; c.track_axis = 'TRACK_NEGATIVE_Z'; c.up_axis = 'UP_Y'

# --- render settings ---
engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items}
sc.render.engine = next(e for e in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT', 'BLENDER_WORKBENCH') if e in engines)
sc.render.resolution_x, sc.render.resolution_y = 1600, 1000
try:
    sc.view_settings.view_transform = 'AgX'
except Exception:
    pass

bpy.ops.file.pack_all()  # keep textures inside the .blend
bpy.ops.wm.save_as_mainfile(filepath=blend_out)
sc.render.filepath = png_out
bpy.ops.render.render(write_still=True)
print("[P3D] saved", blend_out, "and", png_out)
