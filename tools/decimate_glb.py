# Phase 10i (game task 5, lag): decimate a finished car GLB to a triangle budget and keep everything
# else as it is: hierarchy, object and material names, textures (the game finds paint, glass and
# lamps by material name). Config JSON: src, target (triangles), out.
import bpy, sys, json
argv = sys.argv[sys.argv.index("--") + 1:]
cfg = json.load(open(argv[0]))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=cfg["src"])
tri = lambda o: sum(len(p.vertices) - 2 for p in o.data.polygons)
meshes = [o for o in bpy.data.objects if o.type == 'MESH']
total = sum(tri(o) for o in meshes)
print("DEC", cfg["src"], "in tris", total)
if total > cfg["target"]:
    ratio = max(0.05, cfg["target"] / total)
    for o in meshes:
        if tri(o) < 150:
            continue
        bpy.context.view_layer.objects.active = o
        m = o.modifiers.new("dec", 'DECIMATE'); m.ratio = ratio
        bpy.ops.object.modifier_apply(modifier="dec")
print("DEC out tris", sum(tri(o) for o in meshes))
bpy.ops.export_scene.gltf(filepath=cfg["out"], export_format='GLB', export_image_format='AUTO', export_apply=True)
print("DEC done", cfg["out"])
