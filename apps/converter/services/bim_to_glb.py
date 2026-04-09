import ifcopenshell
import ifcopenshell.geom
import numpy as np
from pygltflib import (
    GLTF2,
    Accessor,
    Asset,
    Attributes,
    Buffer,
    BufferView,
    Material,
    Mesh,
    Node,
    PbrMetallicRoughness,
    Primitive,
    Scene,
)


def get_base_color(product):
    try:
        styled_items = product.Representation.Representations[0].Items[0].StyledByItem
        if styled_items:
            style = styled_items[0].Styles[0]
            color = style.Styles[0].SurfaceColour
            return [color.Red, color.Green, color.Blue]
    except Exception:
        pass
    return [0.7, 0.7, 0.7]


def get_material_name(product):
    try:
        material = product.HasAssociations[0].RelatingMaterial
        return material.Name
    except Exception:
        return "Default"


def get_material_idx(name, mat_map, gltf_materials):
    if name not in mat_map:
        mat = Material(
            name=name,
            pbrMetallicRoughness=PbrMetallicRoughness(
                baseColorFactor=[*np.random.rand(3).tolist(), 1.0],
                metallicFactor=0.1,
                roughnessFactor=0.7,
            ),
        )
        gltf_materials.append(mat)
        mat_map[name] = len(gltf_materials) - 1
    return mat_map[name]


def convert_ifc_to_glb(input_file, output_file):

    model = ifcopenshell.open(input_file)

    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)

    vertices, indices, vertex_colors = [], [], []
    mat_map, gltf_materials, primitive_groups, nodes = {}, [], [], []

    project_info = {}

    try:
        project = model.by_type("IfcProject")[0]
        project_info["ProjectName"] = project.Name or "Unknown"
    except:
        project_info["ProjectName"] = "Unknown"

    for product in model.by_type("IfcProduct"):
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            mesh = shape.geometry
            v_offset = len(vertices) // 3

            color = get_base_color(product)
            material_name = get_material_name(product)
            mat_idx = get_material_idx(material_name, mat_map, gltf_materials)

            n_verts = len(mesh.verts) // 3

            vertices.extend(mesh.verts)
            vertex_colors.extend(color * n_verts)

            index_offset = len(indices)

            for i in range(0, len(mesh.faces), 3):
                tri = [
                    v_offset + mesh.faces[i],
                    v_offset + mesh.faces[i + 1],
                    v_offset + mesh.faces[i + 2],
                ]
                indices.extend(tri)

            primitive_groups.append(
                {"index_range": (index_offset, len(indices)), "material": mat_idx}
            )

            node_info = {
                "GlobalId": product.GlobalId,
                "Type": product.is_a(),
                "Name": product.Name,
                "Material": material_name,
            }

            nodes.append(Node(mesh=0, extras=node_info))

        except:
            continue

    vert_bytes = np.array(vertices, dtype=np.float32).tobytes()
    idx_bytes = np.array(indices, dtype=np.uint32).tobytes()
    color_bytes = np.array(vertex_colors, dtype=np.float32).tobytes()

    buffer = Buffer(byteLength=len(vert_bytes) + len(idx_bytes) + len(color_bytes))

    buffer_views = [
        BufferView(buffer=0, byteOffset=0, byteLength=len(vert_bytes), target=34962),
        BufferView(buffer=0, byteOffset=len(vert_bytes), byteLength=len(idx_bytes), target=34963),
        BufferView(
            buffer=0,
            byteOffset=len(vert_bytes) + len(idx_bytes),
            byteLength=len(color_bytes),
            target=34962,
        ),
    ]

    accessors = [
        Accessor(bufferView=0, byteOffset=0, componentType=5126, count=len(vertices) // 3, type="VEC3"),
        Accessor(bufferView=1, byteOffset=0, componentType=5125, count=len(indices), type="SCALAR"),
        Accessor(bufferView=2, byteOffset=0, componentType=5126, count=len(vertex_colors) // 3, type="VEC3"),
    ]

    primitives = []

    for group in primitive_groups:
        i0, i1 = group["index_range"]

        prim_acc_offset = len(accessors)

        accessors.append(
            Accessor(
                bufferView=1,
                byteOffset=i0 * 4,
                componentType=5125,
                count=i1 - i0,
                type="SCALAR",
            )
        )

        primitives.append(
            Primitive(
                attributes=Attributes(POSITION=0, COLOR_0=2),
                indices=prim_acc_offset,
                material=group["material"],
            )
        )

    mesh = Mesh(primitives=primitives)
    scene = Scene(nodes=list(range(len(nodes))))

    gltf = GLTF2(
        asset=Asset(version="2.0"),
        buffers=[buffer],
        bufferViews=buffer_views,
        accessors=accessors,
        meshes=[mesh],
        nodes=nodes,
        scenes=[scene],
        scene=0,
        materials=gltf_materials,
        extras=project_info,
    )

    gltf.set_binary_blob(vert_bytes + idx_bytes + color_bytes)
    gltf.save_binary(output_file)

    return output_file
