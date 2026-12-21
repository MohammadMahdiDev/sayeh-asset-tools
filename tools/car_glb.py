# Sketchfab glTF car -> one GLB for Sayeh: decimate the body parts (wheels kept) to a triangle target.
import bpy, sys
argv = sys.argv[sys.argv.index("--") + 1:]
src, out, target = argv[0], argv[1], int(argv[2])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
def is_wheel(o):
    p = o
    while p:
        if "wheel" in p.name.lower() or p.name.lower().startswith("tire"):
            return True
        p = p.parent
    return False
meshes = [o for o in bpy.data.objects if o.type == 'MESH']
tri = lambda o: sum(len(p.vertices) - 2 for p in o.data.polygons)
total = sum(tri(o) for o in meshes)
body = [o for o in meshes if not is_wheel(o)]
wheel_tris = total - sum(tri(o) for o in body)
print("CAR", src, "tris", total, "wheels", wheel_tris, "objects", [o.name for o in bpy.data.objects][:60])
if total > target:
    ratio = max(0.1, (target - wheel_tris) / max(sum(tri(o) for o in body), 1))
    for o in body:
        if tri(o) < 300:
            continue
        bpy.context.view_layer.objects.active = o
        m = o.modifiers.new("dec", 'DECIMATE')
        m.ratio = ratio
        bpy.ops.object.modifier_apply(modifier="dec")
print("CAR", src, "after", sum(tri(o) for o in meshes))
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_image_format='AUTO', export_apply=True)
print("CAR done", out)
