# Phase 10f: Sketchfab car -> one GLB for Sayeh (assets/cars_v2), driven by a per-car JSON config:
#   drop        regexes: objects whose own or any ancestor's name matches are deleted (logos, interior, mechanics)
#   drop_mats   regexes: faces with a matching material are deleted (logo decals)
#   wheels      how the four wheels become four objects named wheel_FL/FR/RL/RR (Godot rolls nodes named *wheel*):
#               {"join": {"FL": regex, ...}}   join the matching objects per corner
#               {"split": regex}               separate the matching objects into loose parts, sort them by corner
#               {"detect": true}               loose parts of every mesh that are round, low and at the sides
#               {"instance": regex, "at": {"FL": [x, y, z], ...}}  copies of a template wheel at each hub
#   length      the car's real length in metres (longest horizontal side), whole model scaled to it
#   target      triangle budget: body parts decimated to fit (wheels decimated to wheel_target each)
#   tex_max     (optional) longest side of every texture in pixels, larger ones scaled down
#   base_only   (optional) true: only the baseColor textures stay (normal, metallic and roughness unlinked)
import bpy, bmesh, sys, json, re, math
from mathutils import Vector, Matrix
argv = sys.argv[sys.argv.index("--") + 1:]
cfg = json.load(open(argv[0]))
src, out = cfg["src"], cfg["out"]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
tri = lambda o: sum(len(p.vertices) - 2 for p in o.data.polygons)
meshes = lambda: [o for o in bpy.data.objects if o.type == 'MESH']
def names(o):
    p = o
    while p:
        yield p.name
        p = p.parent
for o in bpy.data.objects:
    o["path"] = "/" + "/".join(names(o)) + "/"   # own name first, then every ancestor
def P(o):
    return o.get("path", "/" + o.name + "/")
print("CAR", src, "in tris", sum(tri(o) for o in meshes()), "objects", len(meshes()))
# flatten: every mesh keeps its world transform, no parents (the glTF hierarchy is dropped)
for o in list(bpy.data.objects):
    if o.parent:
        mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw
# drop objects
for rx in cfg.get("drop", []):
    for o in list(meshes()):
        if re.search(rx, P(o), re.I):
            bpy.data.objects.remove(o, do_unlink=True)
for o in list(bpy.data.objects):
    if o.type != 'MESH':
        bpy.data.objects.remove(o, do_unlink=True)
def drop_faces(o, test):
    bm = bmesh.new(); bm.from_mesh(o.data)
    gone = [f for f in bm.faces if test(o, f)]
    bmesh.ops.delete(bm, geom=gone, context='FACES'); bm.to_mesh(o.data); bm.free()
    return len(gone)
for rx in cfg.get("drop_mats", []):
    for o in meshes():
        mats = [m.name if m else "" for m in o.data.materials]
        n = drop_faces(o, lambda ob, f: f.material_index < len(mats) and re.search(rx, mats[f.material_index], re.I))
        if n:
            print("CAR drop_mats", rx, o.name, n)
for o in list(meshes()):
    if len(o.data.polygons) == 0:
        bpy.data.objects.remove(o, do_unlink=True)
# apply transforms so every vertex is in world space
for o in meshes():
    o.data = o.data.copy()
    o.data.transform(o.matrix_world); o.matrix_world = Matrix.Identity(4)
def bbox(objs):
    vs = [v.co for o in objs for v in o.data.vertices]
    lo = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
    hi = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    return lo, hi
def corner(c, mid):
    # Blender is Z-up after the glTF import: glTF x = x, glTF y = z, glTF z = -y
    fb = "F" if (-c.y - mid[1]) * cfg.get("front_sign", 1) > 0 else "R"
    return fb + ("L" if c.x < mid[0] else "R")
def join(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    w = bpy.context.view_layer.objects.active
    w.name = name; w.data.name = name
    bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
    return w
def separate(o):
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True); bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE'); bpy.ops.object.mode_set(mode='OBJECT')
    return [x for x in bpy.context.selected_objects]
lo, hi = bbox(meshes())
mid = ((lo.x + hi.x) / 2, -(lo.y + hi.y) / 2)
W = cfg.get("wheels", {})
groups = {"FL": [], "FR": [], "RL": [], "RR": []}
if "join" in W:
    for k, rx in W["join"].items():
        groups[k] = [o for o in meshes() if re.search(rx, P(o), re.I)]
if "split" in W:
    for o in [o for o in meshes() if re.search(W["split"], P(o), re.I)]:
        for p in separate(o):
            a, b = bbox([p]); groups[corner((a + b) / 2, mid)].append(p)
if W.get("detect"):
    H = hi.z - lo.z
    for o in list(meshes()):
        for p in separate(o):
            a, b = bbox([p]); s = b - a; c = (a + b) / 2
            round_ = abs(s.y - s.z) < 0.25 * max(s.y, s.z) and s.z > 0.2 * H
            if round_ and c.z < lo.z + 0.45 * H and abs(c.x - mid[0]) > 0.5 * (hi.x - lo.x) / 2:
                groups[corner(c, mid)].append(p)
if "instance" in W:
    tmpl = [o for o in meshes() if re.search(W["instance"], P(o), re.I)]
    print("CAR wheel template", [P(o) for o in tmpl])
    for k, at in W["at"].items():
        # template axle along x, outer face toward +x; at = glTF [x, y, z]
        for t in tmpl:
            c = t.copy(); c.data = t.data.copy(); bpy.context.collection.objects.link(c)
            m = Matrix.Translation(Vector((at[0], -at[2], at[1])))
            if at[0] < 0:
                m = m @ Matrix.Scale(-1, 4, Vector((1, 0, 0)))
            c.data.transform(m)
            if at[0] < 0:
                c.data.flip_normals()
            groups[k].append(c)
    for t in tmpl:
        bpy.data.objects.remove(t, do_unlink=True)
wheels = []
for k, objs in groups.items():
    if objs:
        wheels.append(join(objs, "wheel_" + k))
print("CAR wheels", [(w.name, tri(w), [round(x, 3) for x in w.location]) for w in wheels])
# decimate
wt = cfg.get("wheel_target", 800)
for w in wheels:
    if tri(w) > wt:
        bpy.context.view_layer.objects.active = w
        m = w.modifiers.new("dec", 'DECIMATE'); m.ratio = max(0.05, wt / tri(w))
        bpy.ops.object.modifier_apply(modifier="dec")
body = [o for o in meshes() if o not in wheels]
budget = cfg["target"] - sum(tri(w) for w in wheels)
btris = sum(tri(o) for o in body)
if btris > budget:
    ratio = max(0.05, budget / btris)
    for o in body:
        if tri(o) < 200:
            continue
        bpy.context.view_layer.objects.active = o
        m = o.modifiers.new("dec", 'DECIMATE'); m.ratio = ratio
        bpy.ops.object.modifier_apply(modifier="dec")
# real length
if "length" in cfg:
    lo, hi = bbox(meshes())
    k = cfg["length"] / max(hi.x - lo.x, hi.y - lo.y)
    for o in meshes():
        o.data.transform(Matrix.Scale(k, 4)); o.location = o.location * k
    print("CAR scale", round(k, 4))
# Phase 10i (game task 5, lag): smaller textures, baseColor only
if cfg.get("base_only"):
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        nt = mat.node_tree
        for n in nt.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                for inp in ("Normal", "Metallic", "Roughness"):
                    if inp in n.inputs:
                        for l in list(n.inputs[inp].links):
                            nt.links.remove(l)
tm = cfg.get("tex_max")
if tm:
    for im in bpy.data.images:
        w, h = im.size[0], im.size[1]
        if max(w, h) > tm:
            k = tm / max(w, h)
            im.scale(max(1, int(w * k)), max(1, int(h * k)))
            print("CAR tex", im.name, (w, h), "->", tuple(im.size))
lo, hi = bbox(meshes())
print("CAR out tris", sum(tri(o) for o in meshes()), "wheels", len(wheels), "size", [round(x, 3) for x in (hi - lo)])
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_image_format='AUTO', export_apply=True)
print("CAR done", out)
