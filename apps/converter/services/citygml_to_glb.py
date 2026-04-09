# =====================================================
# 🔹 IMPORTS
# =====================================================

# XML-Verarbeitung für CityGML
import xml.etree.ElementTree as ET

# Numerische Verarbeitung (Vertices, Indices)
import numpy as np
import os

# GLTF/GLB Erstellung
from pygltflib import (
    GLTF2, Scene, Node, Mesh, Primitive,
    Buffer, BufferView, Accessor,
    Asset, Material, PbrMetallicRoughness,
    Image, Texture
)

# XML Namespaces für CityGML und GML
GML_VERSION = "{http://www.opengis.net/gml/3.2}"
CGML_BLDG = "{http://www.opengis.net/citygml/building/2.0}"
CGML_VERSION = "{http://www.opengis.net/citygml/2.0}"
APP_NS = "{http://www.opengis.net/citygml/appearance/2.0}"


# =====================================================
# HILFSFUNKTIONEN: GEOMETRIE
# =====================================================

def _parse_poslist(text):
    """
    Wandelt eine GML posList (Koordinatenliste) in 3D-Punkte um.
    
    Beispiel:
    "x1 y1 z1 x2 y2 z2 ..." → [(x1,y1,z1), (x2,y2,z2), ...]
    """
    coords = list(map(float, text.strip().split()))
    pts = []

    # Jeweils 3 Werte = ein Punkt (x, y, z)
    for i in range(0, len(coords), 3):
        pts.append((coords[i], coords[i + 1], coords[i + 2]))

    return pts


def _triangulate_polygon(vertices):
    """
    Trianguliert ein Polygon (Fan-Triangulation).
    
    Beispiel:
    (0,1,2,3) → Dreiecke:
    (0,1,2) und (0,2,3)
    """
    tris = []

    # Fixer Startpunkt (0) → Dreiecke mit Nachbarpunkten
    for i in range(1, len(vertices) - 1):
        tris.append((0, i, i + 1))

    return tris


def _extract_polygons(root):
    """
    Extrahiert alle Polygone aus dem CityGML-Dokument.
    
    Sucht nach:
    <gml:posList>
    """
    polygons = []

    for listPosition in root.findall(f".//{GML_VERSION}posList"):
        pts = _parse_poslist(listPosition.text)

        # Nur gültige Polygone (>= 3 Punkte)
        if len(pts) >= 3:
            polygons.append(pts)

    return polygons


# =====================================================
# Level of Detail EXTRAKTION
# =====================================================

def _extract_lods(root):
    """
    Extrahiert vorhandene LoDs aus CityGML.
    
    Sucht nach Elementen wie:
    - lod1Solid
    - lod2MultiSurface
    usw.
    
    Rückgabe: Liste der gefundenen LoDs (z. B. ["1", "2"])
    """
    foundLOD = set()

    for lod in ("0", "1", "2", "3", "4"):

        for nameGeo in (
            f"{CGML_BLDG}lod{lod}Solid",
            f"{CGML_BLDG}lod{lod}MultiSurface",
            f"{CGML_BLDG}lod{lod}MultiCurve",
            f"{CGML_BLDG}lod{lod}Geometry"
        ):
            if root.findall(f".//{nameGeo}"):
                foundLOD.add(lod)

    return sorted(foundLOD)


# =====================================================
# SEMANTIK AND MATERIAL EXTRAKTION
# =====================================================

def _extract_semantics(root):
    """
    Extrahiert semantische Informationen aus Gebäuden:
    
    - gml:id
    - Klasse (z. B. Wohngebäude)
    - Funktion
    - Nutzung
    - Baujahr
    """
    semantics = {"buildings": []}

    for building in root.findall(f".//{CGML_BLDG}Building"):

        buildingInfo = {}

        # Gebäude-ID
        gmlID = building.get(f"{GML_VERSION[1:-1]}:id") or building.get("gml:id")
        if gmlID:
            buildingInfo["gmlId"] = gmlID

        # Klasse
        cls_el = building.find(f"{CGML_BLDG}class")
        if cls_el is not None and cls_el.text:
            buildingInfo["class"] = cls_el.text.strip()

        # Funktionen (Liste)
        func = building.findall(f"{CGML_BLDG}function")
        if func:
            buildingInfo["function"] = [
                el.text.strip() for el in func if el.text
            ]

        # Nutzung (Liste)
        usageInfo = building.findall(f"{CGML_BLDG}usage")
        if usageInfo:
            buildingInfo["usage"] = [
                el.text.strip() for el in usageInfo if el.text
            ]

        # Baujahr
        constYear = building.find(f"{CGML_BLDG}yearOfConstruction")
        if constYear is not None and constYear.text:
            buildingInfo["yearOfConstruction"] = constYear.text.strip()

        if buildingInfo:
            semantics["buildings"].append(buildingInfo)

    return semantics


def _extract_materials(root, base_path):
    """
    Extrahiert die Materialien
    
    """
    materials = []
    images = []
    textures = []

    # default fallback
    default_mat = Material(
        pbrMetallicRoughness=PbrMetallicRoughness(
            baseColorFactor=[0.8, 0.8, 0.8, 1.0]
        )
    )
    materials.append(default_mat)

    for app in root.findall(f".//{APP_NS}Appearance"):

        # COLORS
        for mat in app.findall(f".//{APP_NS}X3DMaterial"):
            col = mat.find(f"{APP_NS}diffuseColor")
            if col is not None:
                rgb = list(map(float, col.text.split()))
                materials.append(Material(
                    pbrMetallicRoughness=PbrMetallicRoughness(
                        baseColorFactor=[rgb[0], rgb[1], rgb[2], 1.0]
                    )
                ))

        # TEXTURES
        for tex in app.findall(f".//{APP_NS}ParameterizedTexture"):
            img = tex.find(f"{APP_NS}imageURI")
            if img is None:
                continue

            uri = img.text.strip()
            full_path = os.path.join(base_path, uri)

            images.append(Image(uri=uri))
            textures.append(Texture(source=len(images)-1))

            materials.append(Material(
                pbrMetallicRoughness=PbrMetallicRoughness(
                    baseColorTexture={"index": len(textures)-1}
                )
            ))

    return materials, images, textures

# =====================================================
# CITYGML → GLB
# =====================================================

def convert_citygml_to_glb(input_file, output_file):
    """
    Konvertiert eine CityGML-Datei in eine GLB-Datei.
    
    Schritte:
    1. XML einlesen
    2. Geometrie extrahieren
    3. Triangulieren
    4. GLTF Struktur erzeugen
    5. Binärdaten speichern
    """

    # XML laden
    tree = ET.parse(input_file)
    root = tree.getroot()
    base_path = os.path.dirname(input_file)

    # Polygone extrahieren
    polygons = _extract_polygons(root)

    vertices = []
    indices = []
    vertex_map = {}

    # Verhindert doppelte Vertices
    def get_index(v):
        if v not in vertex_map:
            vertex_map[v] = len(vertices)
            vertices.append(v)
        return vertex_map[v]

    # Polygone → Dreiecke → Indices
    for poly in polygons:
        tris = _triangulate_polygon(poly)

        for tri in tris:
            for idx in tri:
                indices.append(get_index(poly[idx]))

    # Fehler falls keine Geometrie gefunden
    if not vertices:
        raise ValueError("Keine Geometrie gefunden")

    # NumPy Arrays erstellen
    vertices_np = np.array(vertices, dtype=np.float32)
    indices_np = np.array(indices, dtype=np.uint32)

    # In Bytes umwandeln (für GLB)
    vertex_bytes = vertices_np.tobytes()
    index_bytes = indices_np.tobytes()

    combined = vertex_bytes + index_bytes

    # Buffer Definition
    buffer = Buffer(byteLength=len(combined))

    # Vertex Buffer
    vertex_view = BufferView(
        buffer=0,
        byteOffset=0,
        byteLength=len(vertex_bytes),
        target=34962  # ARRAY_BUFFER from WEBGL
    )

    # Index Buffer
    index_view = BufferView(
        buffer=0,
        byteOffset=len(vertex_bytes),
        byteLength=len(index_bytes),
        target=34963  # ELEMENT_ARRAY_BUFFER from WEBGL
    )

    # Vertex Accessor
    accessor_vertices = Accessor(
        bufferView=0,
        componentType=5126,  # FLOAT
        count=len(vertices),
        type="VEC3",
        max=vertices_np.max(axis=0).tolist(),
        min=vertices_np.min(axis=0).tolist()
    )

    # Index Accessor
    accessor_indices = Accessor(
        bufferView=1,
        componentType=5125,  # UINT
        count=len(indices),
        type="SCALAR"
    )

    # Mesh Definition
    primitive = Primitive(
        attributes={"POSITION": 0},
        indices=1
    )

    mesh = Mesh(primitives=[primitive])
    node = Node(mesh=0)
    scene = Scene(nodes=[0])

    # Zusatzinformationen (nicht in Geometrie)
    lods = _extract_lods(root)
    semantics = _extract_semantics(root)
    materials, images, textures = _extract_materials(root, base_path)
    
    extras = {
        "lods": lods,
        "semantics": semantics
    }

    # GLTF/GLB erstellen
    gltf = GLTF2(
        asset=Asset(version="2.0"),
        buffers=[buffer],
        bufferViews=[vertex_view, index_view],
        accessors=[accessor_vertices, accessor_indices],
        meshes=[mesh],
        nodes=[node],
        scenes=[scene],
        scene=0,
        extras=extras
    )

    # Binärdaten setzen und speichern
    gltf.set_binary_blob(combined)
    gltf.save_binary(output_file)

    return output_file