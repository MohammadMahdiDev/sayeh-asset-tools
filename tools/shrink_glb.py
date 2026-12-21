import bpy, sys, os
argv = sys.argv[sys.argv.index("--") + 1:]
src, outdir, name, target = argv[0], argv[1], argv[2], int(argv[3])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.data.objects if o.type == 'MESH']
total = 0
for o in meshes:
    total += sum(len(p.vertices) - 2 for p in o.data.polygons)
print("PERSON", name, "tris", total, "meshes", len(meshes), "anims", [a.name for a in bpy.data.actions])
ratio = min(1.0, target / max(total, 1))
for o in meshes:
    bpy.context.view_layer.objects.active = o
    m = o.modifiers.new("dec", 'DECIMATE')
    m.ratio = ratio
    m.use_collapse_triangulate = True
    while o.modifiers.find("dec") > 0:
        bpy.ops.object.modifier_move_up(modifier="dec")
    bpy.ops.object.modifier_apply(modifier="dec")
total2 = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
print("PERSON", name, "after", total2)
# textures: base colour 1024, the rest 512, named like the other people
seen = {}
for mat in bpy.data.materials:
    if not mat.use_nodes:
        continue
    for nd in mat.node_tree.nodes:
        if nd.type != 'TEX_IMAGE' or nd.image is None or nd.image.name in seen:
            continue
        img = nd.image
        links = [l.to_socket.name for l in mat.node_tree.links if l.from_node == nd]
        kind = "baseColor" if any("Base Color" in s for s in links) else ("normal" if any("Color" == s for s in links) and img.colorspace_settings.name != 'sRGB' else "other")
        px = 1024 if kind == "baseColor" else 512
        if img.size[0] > px:
            img.scale(px, px)
        seen[img.name] = kind
        print("PERSON", name, "image", img.name, kind, links, img.size[0])
os.makedirs(outdir, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=os.path.join(outdir, name + ".gltf"), export_format='GLTF_SEPARATE',
    export_image_format='JPEG', export_jpeg_quality=82, export_animations=True, export_skins=True,
    export_yup=True, export_apply=False)
print("PERSON", name, "done")
