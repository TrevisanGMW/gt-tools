"""
MetaHuman Wrinkle Maps - Rebuilds Epic's wrinkle and animated color maps with standard Maya nodes.

Epic's assembler (with "Import Textures") creates DirectX 11 shaders. The head shader blends three animated color
maps and three wrinkle normal maps over the base maps, weighted by RigLogic outputs (FRM_WMmultipliers) and mask
texture channels:

    result = base + sum over maps of (map - base) * sum over terms of (weight * mask channel)

DX11 shaders only draw in the DirectX 11 viewport. This module reads which weight and mask channel go with which map
from Epic's own shader file (so it follows Epic's updates) and rebuilds the same blend with utility nodes feeding a
standardSurface:
    - Animated color: viewport (Viewport 2.0, OpenGL or DirectX) and Arnold.
    - Wrinkle normals: Arnold (aiNormalMap). Without Arnold, the base normal map is used.

The DX11 shaders are kept in the scene (unassigned), so they can be reassigned at any time.

The parser is pure Python (testable outside Maya). The builders receive "cmds" (maya.cmds) as an argument.
"""

import logging
import re
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

KIND_COLOR = "color"
KIND_NORMAL = "normal"
DX11_NODE_TYPE = "dx11Shader"
DX11_PLUGIN = "dx11Shader"
ARNOLD_PLUGIN = "mtoa"
SHADER_SUFFIX = "_standard_shader"
NODE_PREFIX = "wrinkle"
DEFAULT_ROUGHNESS = 0.45
_TERM_PATTERN = re.compile(
    r"anim(Color|Normal)Delta_(\d+)\s*\*\s*maskWeight_(\d+)\s*\*\s*maskChannelVal_(\d+)"
)
_CHANNEL_PATTERN = re.compile(r"maskChannelVal_(\d+)\s*=\s*maskChannel_(\d+)\.Sample\([^;]*?\)\.([rgba])\b")
_CHANNEL_OUTPUTS = {"r": "outColorR", "g": "outColorG", "b": "outColorB", "a": "outAlpha"}


# ------------------------------------------------------------------ parser (pure)
def parse_wrinkle_terms(shader_text):
    """Reads the wrinkle blend of Epic's head shader (.fx source).

    Args:
        shader_text (str): Shader source.

    Returns:
        dict: {"color": {map index: [(weight index, channel index)]}, "normal": {...},
               "channels": {channel index: (mask texture index, channel letter)}}.
    """
    terms = {KIND_COLOR: {}, KIND_NORMAL: {}}
    for kind, map_index, weight_index, channel_index in _TERM_PATTERN.findall(shader_text or ""):
        kind_key = KIND_COLOR if kind == "Color" else KIND_NORMAL
        terms[kind_key].setdefault(int(map_index), []).append((int(weight_index), int(channel_index)))
    channels = {}
    for channel_index, texture_index, letter in _CHANNEL_PATTERN.findall(shader_text or ""):
        channels[int(channel_index)] = (int(texture_index), letter)
    terms["channels"] = channels
    return terms


def count_terms(terms):
    """Counts the parsed weighted terms.

    Args:
        terms (dict): Result of parse_wrinkle_terms.

    Returns:
        int: Number of (weight, channel) terms over both kinds.
    """
    return sum(len(pairs) for kind in (KIND_COLOR, KIND_NORMAL) for pairs in terms.get(kind, {}).values())


def group_in_threes(items):
    """Splits a list into chunks of three (one multiplyDivide node handles three products).

    Args:
        items (list): Items.

    Returns:
        list: Lists of up to three items.
    """
    return [items[index:index + 3] for index in range(0, len(items), 3)]


# ------------------------------------------------------------------ scene helpers
def get_source_plug(cmds, plug):
    """Gets the plug connected into a plug.

    Args:
        cmds (module): maya.cmds.
        plug (str): Destination plug.

    Returns:
        str: Source plug, or an empty string.
    """
    sources = cmds.listConnections(plug, source=True, destination=False, plugs=True) or []
    return sources[0] if sources else ""


def get_texture_path(cmds, shader, attribute):
    """Gets the image of the file node connected to a DX11 shader texture attribute.

    Args:
        cmds (module): maya.cmds.
        shader (str): DX11 shader.
        attribute (str): Texture attribute. e.g. "DiffuseTexture".

    Returns:
        str: Image path, or an empty string.
    """
    if not cmds.attributeQuery(attribute, node=shader, exists=True):
        return ""
    source = get_source_plug(cmds, f"{shader}.{attribute}")
    if not source:
        return ""
    node = source.split(".")[0]
    if cmds.nodeType(node) != "file":
        return ""
    return cmds.getAttr(f"{node}.fileTextureName") or ""


class NetworkBuilder:
    """Creates the utility nodes of one converted shader (keeps node names and file nodes unique)."""

    def __init__(self, cmds, name):
        """Initializes the builder.

        Args:
            cmds (module): maya.cmds.
            name (str): Base name. e.g. "head".
        """
        self.cmds = cmds
        self.name = name
        self.place_node = ""
        self.file_nodes = {}

    def create(self, node_type, suffix, as_texture=False):
        """Creates a utility or texture node.

        Args:
            node_type (str): Node type.
            suffix (str): Name suffix.
            as_texture (bool, optional): Create as a texture node.

        Returns:
            str: Node name.
        """
        flags = {"asTexture": True} if as_texture else {"asUtility": True}
        return self.cmds.shadingNode(node_type, name=f"{self.name}_{NODE_PREFIX}_{suffix}", **flags)

    def get_file_node(self, image_path, color_space):
        """Gets (or creates) a file node for an image, sharing one place2dTexture.

        Args:
            image_path (str): Image path.
            color_space (str): "sRGB" or "Raw".

        Returns:
            str: File node.
        """
        key = (os.path.normcase(os.path.normpath(image_path)), color_space)
        if key in self.file_nodes:
            return self.file_nodes[key]
        cmds = self.cmds
        if not self.place_node:
            self.place_node = self.create("place2dTexture", "place2d")
        base_name = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(os.path.basename(image_path))[0])
        file_node = self.create("file", f"{base_name}_file", as_texture=True)
        for attribute in ("coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV", "stagger", "wrapU",
                          "wrapV", "repeatUV", "offset", "rotateUV", "noiseUV", "vertexUvOne", "vertexUvTwo",
                          "vertexUvThree", "vertexCameraOne"):
            cmds.connectAttr(f"{self.place_node}.{attribute}", f"{file_node}.{attribute}", force=True)
        cmds.connectAttr(f"{self.place_node}.outUV", f"{file_node}.uvCoord", force=True)
        cmds.connectAttr(f"{self.place_node}.outUvFilterSize", f"{file_node}.uvFilterSize", force=True)
        cmds.setAttr(f"{file_node}.fileTextureName", image_path.replace("\\", "/"), type="string")
        cmds.setAttr(f"{file_node}.ignoreColorSpaceFileRules", True)
        cmds.setAttr(f"{file_node}.colorSpace", color_space, type="string")
        cmds.setAttr(f"{file_node}.alphaIsLuminance", False)
        self.file_nodes[key] = file_node
        return file_node

    def connect_or_set(self, source_plug, destination_plug, value=0.0):
        """Connects a plug, or sets a value when there is no source.

        Args:
            source_plug (str): Source plug (may be empty).
            destination_plug (str): Destination plug.
            value (float, optional): Value used without a source.
        """
        if source_plug:
            self.cmds.connectAttr(source_plug, destination_plug, force=True)
        else:
            self.cmds.setAttr(destination_plug, value)


def build_blend_factor(builder, shader, pairs, channels, label):
    """Builds sum(weight * mask channel) for one animated map.

    Args:
        builder (NetworkBuilder): Node builder.
        shader (str): DX11 head shader (holds the weight and mask connections).
        pairs (list): (weight index, channel index) terms.
        channels (dict): Channel index to (mask texture index, channel letter).
        label (str): Name label. e.g. "color0".

    Returns:
        str: Output plug of the factor (float), or an empty string when no term is usable.
    """
    cmds = builder.cmds
    products = []
    for pair_index, chunk in enumerate(group_in_threes(pairs)):
        multiply = builder.create("multiplyDivide", f"{label}_weights{pair_index:02d}")
        for axis, (weight_index, channel_index) in zip("XYZ", chunk):
            texture_index, letter = channels.get(channel_index, (channel_index, "r"))
            mask_path = get_texture_path(cmds, shader, f"maskChannel_{texture_index:02d}")
            if not mask_path:
                continue
            mask_node = builder.get_file_node(mask_path, "Raw")
            cmds.connectAttr(f"{mask_node}.{_CHANNEL_OUTPUTS[letter]}", f"{multiply}.input1{axis}", force=True)
            weight_attr = f"{shader}.maskWeight_{weight_index:02d}"
            weight_source = get_source_plug(cmds, weight_attr)
            builder.connect_or_set(weight_source, f"{multiply}.input2{axis}", cmds.getAttr(weight_attr))
            products.append(f"{multiply}.output{axis}")
    if not products:
        return ""
    total = builder.create("plusMinusAverage", f"{label}_factor")
    for index, product in enumerate(products):
        cmds.connectAttr(product, f"{total}.input1D[{index}]", force=True)
    return f"{total}.output1D"


def build_map_blend(builder, shader, kind, terms, base_path, map_attribute, color_space):
    """Builds base + sum((map - base) * factor) for color or normal maps.

    Args:
        builder (NetworkBuilder): Node builder.
        shader (str): DX11 head shader.
        kind (str): KIND_COLOR or KIND_NORMAL.
        terms (dict): Result of parse_wrinkle_terms.
        base_path (str): Base map image.
        map_attribute (str): Animated map attribute prefix. e.g. "animColorMap_".
        color_space (str): Color space of the maps.

    Returns:
        tuple: (str, int) Output plug (color) and number of animated maps used.
    """
    cmds = builder.cmds
    base_node = builder.get_file_node(base_path, color_space)
    total = builder.create("plusMinusAverage", f"{kind}_sum")
    cmds.connectAttr(f"{base_node}.outColor", f"{total}.input3D[0]", force=True)
    used_maps = 0
    for map_index, pairs in sorted(terms[kind].items()):
        map_path = get_texture_path(cmds, shader, f"{map_attribute}{map_index:02d}")
        if not map_path:
            continue
        label = f"{kind}{map_index}"
        factor = build_blend_factor(builder, shader, pairs, terms["channels"], label)
        if not factor:
            continue
        map_node = builder.get_file_node(map_path, color_space)
        delta = builder.create("plusMinusAverage", f"{label}_delta")
        cmds.setAttr(f"{delta}.operation", 2)  # Subtract
        cmds.connectAttr(f"{map_node}.outColor", f"{delta}.input3D[0]", force=True)
        cmds.connectAttr(f"{base_node}.outColor", f"{delta}.input3D[1]", force=True)
        scaled = builder.create("multiplyDivide", f"{label}_scaled")
        cmds.connectAttr(f"{delta}.output3D", f"{scaled}.input1", force=True)
        for axis in "XYZ":
            cmds.connectAttr(factor, f"{scaled}.input2{axis}", force=True)
        used_maps += 1
        cmds.connectAttr(f"{scaled}.output", f"{total}.input3D[{used_maps}]", force=True)
    return f"{total}.output3D", used_maps


def connect_static_normal(builder, normal_path, surface):
    """Connects a tangent space normal map through bump2d (works in the viewport and Arnold).

    Args:
        builder (NetworkBuilder): Node builder.
        normal_path (str): Normal map image.
        surface (str): standardSurface node.
    """
    cmds = builder.cmds
    normal_node = builder.get_file_node(normal_path, "Raw")
    bump = builder.create("bump2d", "normal_bump")
    cmds.setAttr(f"{bump}.bumpInterp", 1)  # Tangent space normals
    cmds.connectAttr(f"{normal_node}.outAlpha", f"{bump}.bumpValue", force=True)
    cmds.connectAttr(f"{bump}.outNormal", f"{surface}.normalCamera", force=True)


def is_arnold_available(cmds):
    """Loads Arnold (mtoa) when possible.

    Args:
        cmds (module): maya.cmds.

    Returns:
        bool: True when the aiNormalMap node can be created.
    """
    try:
        if not cmds.pluginInfo(ARNOLD_PLUGIN, query=True, loaded=True):
            cmds.loadPlugin(ARNOLD_PLUGIN, quiet=True)
    except Exception as error:
        logger.debug(f"Arnold is not available: {error}")
        return False
    return "aiNormalMap" in (cmds.ls(nodeTypes=True) or [])


def create_surface(cmds, name, shading_engine):
    """Creates a standardSurface and assigns it to the members of a shading engine.

    Args:
        cmds (module): maya.cmds.
        name (str): Base name. e.g. "head".
        shading_engine (str): DX11 shading engine whose members get the new shader.

    Returns:
        str: standardSurface node.
    """
    surface = cmds.shadingNode("standardSurface", asShader=True, name=f"{name}{SHADER_SUFFIX}")
    new_engine = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{surface}SG")
    cmds.connectAttr(f"{surface}.outColor", f"{new_engine}.surfaceShader", force=True)
    cmds.setAttr(f"{surface}.specularRoughness", DEFAULT_ROUGHNESS)
    members = cmds.sets(shading_engine, query=True) or []
    if members:
        cmds.sets(members, edit=True, forceElement=new_engine)
    return surface


def convert_dx11_shader(cmds, shader, use_arnold):
    """Converts one DX11 shader to a standardSurface (the head also gets wrinkle and animated color maps).

    Args:
        cmds (module): maya.cmds.
        shader (str): DX11 shader.
        use_arnold (bool): Arnold is available (wrinkle normals use aiNormalMap).

    Returns:
        dict: Summary with "shader", "surface", "color_maps", "normal_maps" and "terms".
    """
    engines = cmds.listConnections(shader, type="shadingEngine") or []
    name = shader.replace("shader_", "").replace("_shader", "") or shader
    summary = {"shader": shader, "surface": "", "color_maps": 0, "normal_maps": 0, "terms": 0}
    base_color = get_texture_path(cmds, shader, "DiffuseTexture")
    if not engines or not base_color:
        return summary
    builder = NetworkBuilder(cmds, name)
    surface = create_surface(cmds, name, engines[0])
    summary["surface"] = surface
    shader_file = cmds.getAttr(f"{shader}.shader") if cmds.attributeQuery("shader", node=shader, exists=True) else ""
    terms = {KIND_COLOR: {}, KIND_NORMAL: {}, "channels": {}}
    if shader_file and os.path.isfile(shader_file):
        with open(shader_file, "r", encoding="utf-8", errors="replace") as shader_source:
            terms = parse_wrinkle_terms(shader_source.read())
    summary["terms"] = count_terms(terms)
    color_plug, summary["color_maps"] = build_map_blend(
        builder, shader, KIND_COLOR, terms, base_color, "animColorMap_", "sRGB")
    cmds.connectAttr(color_plug, f"{surface}.baseColor", force=True)
    base_normal = get_texture_path(cmds, shader, "NormalTexture")
    if not base_normal:
        return summary
    if use_arnold and terms[KIND_NORMAL]:
        normal_plug, summary["normal_maps"] = build_map_blend(
            builder, shader, KIND_NORMAL, terms, base_normal, "animNormalMap_", "Raw")
        normal_map = cmds.shadingNode("aiNormalMap", asUtility=True, name=f"{name}_{NODE_PREFIX}_normal_map")
        cmds.connectAttr(normal_plug, f"{normal_map}.input", force=True)
        if cmds.attributeQuery("NormalCoordsysY", node=shader, exists=True):
            cmds.setAttr(f"{normal_map}.invertY", bool(cmds.getAttr(f"{shader}.NormalCoordsysY")))
        cmds.connectAttr(f"{normal_map}.outValue", f"{surface}.normalCamera", force=True)
    else:
        connect_static_normal(builder, base_normal, surface)
    return summary


def build_standard_shaders(cmds):
    """Converts every DX11 shader in the scene to a standardSurface with wrinkle and animated color maps.

    Args:
        cmds (module): maya.cmds.

    Returns:
        dict: Summary with "shaders" (list of convert_dx11_shader summaries) and "arnold" (bool).
    """
    try:
        if not cmds.pluginInfo(DX11_PLUGIN, query=True, loaded=True):
            cmds.loadPlugin(DX11_PLUGIN, quiet=True)
    except Exception as error:
        logger.debug(f"DX11 shader plugin not loaded: {error}")
    shaders = cmds.ls(type=DX11_NODE_TYPE) or []
    use_arnold = bool(shaders) and is_arnold_available(cmds)
    summaries = [convert_dx11_shader(cmds, shader, use_arnold) for shader in shaders]
    return {"shaders": [summary for summary in summaries if summary["surface"]], "arnold": use_arnold}
