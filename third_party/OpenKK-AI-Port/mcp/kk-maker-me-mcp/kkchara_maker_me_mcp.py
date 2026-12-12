"""Stdio MCP server for Koikatsu (KK) Legacy V1 Maker and MaterialEditor file queues."""

from dataclasses import dataclass
import csv
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from kkchara import maker_control, me_control

VERSION = "1.0.0-v1"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PROCESS_NAMES = {"koikatu.exe": "kk"}


def string(description, **constraints):
    return dict(type="string", minLength=1, description=description, **constraints)


def integer(low, high, description=""):
    return dict(type="integer", minimum=low, maximum=high, description=description)


def number(low=-3.4028234e38, high=3.4028234e38):
    return dict(type="number", minimum=low, maximum=high)


def vector(size, item=None):
    return dict(type="array", minItems=size, maxItems=size, items=item or number())


def choice(*values):
    return dict(type="string", enum=list(values))


def object_schema(properties, required=(), **rules):
    return dict(type="object", properties=properties, required=list(required), additionalProperties=False, **rules)


def needs_any(*keys):
    return {"anyOf": [{"required": [key]} for key in keys]}


BOOL = {"type": "boolean"}
PATH = string("Absolute local filesystem path.")
SHA = string("SHA-256 in hexadecimal.", pattern="^[0-9a-fA-F]{64}$")
INSTANCE = integer(-(2**31), 2**31 - 1, "Unity instance ID from maker_status.")
ROUTING = {
    "game": dict(choice("auto", "kk"), default="auto", description="Game edition (Koikatsu KK)."),
    "game_root": string("Override the Koikatsu (KK) installation directory (defaults to KK_GAME_ROOT)."),
    "timeout": dict(number(0.1, 600), description="Receipt timeout in seconds per queue request."),
}
MAKER_GUARDS = {
    "character": string("Exact Maker character object name."),
    "expectedCharacterFullname": string("Optional card name guard from maker_status."),
    "expectedCharacterInstanceId": INSTANCE,
    "expectedCameraInstanceId": INSTANCE,
}
FRAME = {"framing": choice("current", "head", "body")}
DIMENSIONS = {"width": integer(64, 4096), "height": integer(64, 4096)}
BACKGROUND = {"background": vector(4, number(0, 1)), "useBackground": BOOL}
SELECTORS = {
    "characterId": string("Exact ME characterId from me_inventory."),
    "objectType": choice("Character", "Clothing", "Accessory", "Hair"),
    "slot": integer(-1, 2**31 - 1, "Object slot from ME inventory. Use -1 for any slot."),
    "objectId": string("ME objectId from me_inventory."),
    "materialId": string("Exact ME materialId from me_inventory."),
    "rendererId": string("Exact ME rendererId from me_inventory."),
    "materialNamePattern": string("Material name pattern."),
    "materialRolePattern": string("Material role pattern."),
    "shaderNamePattern": string("Shader name pattern."),
    "rendererNamePattern": string("Renderer name pattern."),
    "regionPattern": string("Renderer region pattern, such as body or head."),
    "propertyName": string("ME property name without the leading underscore.", pattern="^[^_].*$"),
    "propertyType": choice("Float", "Color", "Keyword", "Texture", "TextureOffset", "TextureScale", "Shader", "RenderQueue"),
}
ME_GUARDS = {
    "expectedInventoryId": string("Inventory ID returned by me_resolve.", pattern="^inv-[0-9a-f]{24}$"),
    "expectedSelectionDigest": string("Selection digest from me_resolve for this action.", pattern="^sel-[0-9a-f]{24}$"),
    "expectedTargetCount": integer(1, 256, "Target count from me_resolve."),
}
ME_OPTIONS = {"allowPartialBindings": BOOL, "allowCrossRegionBindings": BOOL, "includeInventory": BOOL}
RESET_PROPERTY_RULE = {
    "anyOf": [
        {"required": ["propertyName"]},
        {"properties": {"propertyType": {"enum": ["Shader", "RenderQueue"]}}},
    ]
}
RENDERER_PROPERTY = choice("Enabled", "ShadowCastingMode", "ReceiveShadows", "RecalculateNormals", "UpdateWhenOffscreen")
COLOR_SPACE = choice("srgb", "linear")


@dataclass(frozen=True)
class Tool:
    backend: str
    action: str
    description: str
    schema: dict


TOOLS = {}


def maker(action, description, properties=None, required=(), **rules):
    fields = dict(ROUTING, **MAKER_GUARDS, **(properties or {}))
    TOOLS["maker_" + action.replace("-", "_")] = Tool(
        "maker", action, description, object_schema(fields, required, **rules)
    )


def me(name, action, description, properties=None, required=(), *, scoped=False, guarded=False, **rules):
    fields = dict(ROUTING)
    if scoped:
        fields.update(SELECTORS)
    if guarded:
        fields.update(ME_GUARDS)
        fields.update(ME_OPTIONS)
        required = (*required, *me_control.GUARDS)
    fields.update(properties or {})
    TOOLS["me_" + name] = Tool("me", action, description, object_schema(fields, required, **rules))


# Koikatsu (KK) Legacy V1 Maker tools (12)
maker("status", "Read KK Maker readiness, character and camera IDs, and native capabilities.")
maker("camera-get", "Read the current Maker camera.")
maker(
    "camera-set",
    "Set Maker camera vectors or a built-in head/body framing.",
    dict(
        FRAME,
        **DIMENSIONS,
        target=vector(3, number(-100, 100)),
        rotation=vector(3, number(-360, 360)),
        direction=vector(3, number(-100, 100)),
        fieldOfView=number(5, 100),
    ),
    anyOf=[
        {"required": ["target", "rotation", "direction", "fieldOfView"]},
        {"required": ["framing"], "properties": {"framing": {"enum": ["head", "body"]}}},
    ],
)
maker(
    "capture",
    "Render a Maker PNG with the current camera or requested framing.",
    dict(FRAME, **DIMENSIONS, **BACKGROUND, path=PATH),
    ("path",),
    anyOf=[{"properties": {"useBackground": {"const": False}}}, {"required": ["background"]}],
)
maker(
    "load-card",
    "Load an existing character PNG with a SHA-256 and Maker identity guard.",
    {"path": PATH, "expectedSha256": SHA},
    ("path",),
)
maker(
    "save-card",
    "Save the current character to a new PNG. The default preserves the existing portrait.",
    dict(
        BACKGROUND,
        path=PATH,
        portrait=dict(choice("preserve", "head"), default="preserve"),
        pureWhiteBackground=BOOL,
    ),
    ("path",),
)
maker("coordinate", "Switch to an existing native card coordinate.", {"coordinate": integer(0, 6)}, ("coordinate",))
maker(
    "clothes-state",
    "Set a clothing slot state (0=normal, 1=half-off, 2/3=off) or select indoor/outdoor shoes.",
    {
        "coordinate": integer(0, 6),
        "clothesKind": integer(0, 8),
        "clothesState": integer(0, 3),
        "shoesType": integer(0, 1),
    },
    anyOf=[{"required": ["clothesKind", "clothesState"]}, {"required": ["shoesType"]}],
    dependentRequired={"clothesKind": ["clothesState"], "clothesState": ["clothesKind"]},
)
maker("pose-list", "List native pose IDs and the current pose-catalog checksum.")
maker("pose-get", "Read the currently active Maker pose and normalized time.")
maker(
    "pose-set",
    "Apply an exact pose ID from maker_pose_list.",
    {"poseId": string("Exact native pose ID."), "expectedPoseCatalogSha256": SHA, "normalizedTime": number(-1, 1)},
    ("poseId",),
)
maker("zipmod-reload", "Run the loaded community Sideloader's qualified background hot-reload method.")

# MaterialEditor & Native Body/Skin tools (18)
me("inventory", "inventory", "List ME objects, renderer and material IDs, runtime properties and state digests.")
me(
    "resolve",
    "resolve",
    "Resolve selectors and return the action-specific inventory, target count and selection digest.",
    {"plannedAction": choice(*me_control.PLANNED_ACTIONS)},
    ("plannedAction",),
    scoped=True,
)
me(
    "set_color",
    "set-color",
    "Set a material color override using shader-native float channels.",
    {"colorR": number(), "colorG": number(), "colorB": number(), "colorA": dict(number(), default=1)},
    ("propertyName", "colorR", "colorG", "colorB"),
    scoped=True,
    guarded=True,
)
me(
    "set_float",
    "set-float",
    "Set a material float override.",
    {"floatValue": number(-1e6, 1e6)},
    ("propertyName", "floatValue"),
    scoped=True,
    guarded=True,
)
me(
    "set_keyword",
    "set-keyword",
    "Set a material keyword override.",
    {"boolValue": BOOL},
    ("propertyName", "boolValue"),
    scoped=True,
    guarded=True,
)
me(
    "set_render_queue",
    "set-render-queue",
    "Set a material's render queue.",
    {"intValue": integer(-1, 5000)},
    ("intValue",),
    scoped=True,
    guarded=True,
)
me(
    "set_renderer",
    "set-renderer",
    "Set an ME renderer override with undo support.",
    {"propertyName": RENDERER_PROPERTY, "intValue": integer(0, 3)},
    ("propertyName", "intValue"),
    scoped=True,
    guarded=True,
)
me(
    "set_shader",
    "set-shader",
    "Set a material shader override using its exact name.",
    {"stringValue": string("Exact installed shader name.")},
    ("stringValue",),
    scoped=True,
    guarded=True,
)
me(
    "set_texture",
    "set-texture",
    "Stage a PNG/JPEG by SHA-256 and assign it to a material property.",
    {"texturePath": PATH, "textureSha256": SHA},
    ("propertyName", "texturePath"),
    scoped=True,
    guarded=True,
)
me(
    "set_texture_st",
    "set-texture-st",
    "Set one texture offset or scale. Resolve the corresponding set-texture-offset or set-texture-scale action.",
    {"component": choice("offset", "scale"), "vectorX": number(), "vectorY": number()},
    ("propertyName", "component", "vectorX", "vectorY"),
    scoped=True,
    guarded=True,
)
me(
    "export_texture",
    "export-texture",
    "Export each runtime texture binding of an exact material to PNG.",
    {"textureColorSpace": COLOR_SPACE, "expectedTargetCount": {"type": "integer", "const": 1}},
    ("characterId", "materialId", "propertyName", "textureColorSpace"),
    scoped=True,
    guarded=True,
)
me(
    "reset_property",
    "reset-property",
    "Reset one stored material property override.",
    required=("propertyType",),
    scoped=True,
    guarded=True,
    **RESET_PROPERTY_RULE,
)
me(
    "reset_renderer",
    "reset-renderer",
    "Reset one stored renderer property override.",
    {"propertyName": RENDERER_PROPERTY},
    ("propertyName",),
    scoped=True,
    guarded=True,
)
me(
    "revert_last",
    "revert-last",
    "Undo the latest ME transaction if the inventory and transaction ID still match.",
    {
        "expectedInventoryId": ME_GUARDS["expectedInventoryId"],
        "transactionId": string("Latest transactionId."),
        "includeInventory": BOOL,
    },
    ("expectedInventoryId", "transactionId"),
)

CHARACTER_ID = {"characterId": SELECTORS["characterId"]}
STATE_GUARDS = dict(CHARACTER_ID, expectedInventoryId=ME_GUARDS["expectedInventoryId"], includeInventory=BOOL)
me("anatomy_get", "maker-anatomy-get", "Read native Maker body and ABMX residuals for one character.", CHARACTER_ID, ("characterId",))
me("body_render_get", "maker-body-render-get", "Read Maker skin colors and gloss for one character.", CHARACTER_ID, ("characterId",))
me(
    "body_render_set",
    "maker-body-render-set",
    "Change selected native skin colors and gloss using the current state digest.",
    dict(
        STATE_GUARDS,
        expectedMakerBodyRenderDigest=string("stateDigest from me_body_render_get."),
        skinMainColor=vector(4, number(0, 1)),
        skinSubColor=vector(4, number(0, 1)),
        skinGlossPower=number(0, 1),
    ),
    ("characterId", "expectedInventoryId", "expectedMakerBodyRenderDigest"),
    **needs_any("skinMainColor", "skinSubColor", "skinGlossPower"),
)

NATIVE_BODY = {
    "shapeValueBodyNames": vector(44, string("Original Maker slider name.")),
    "shapeValueBody": vector(44, number(0, 1)),
    "bustSoftness": number(0, 1),
    "bustWeight": number(0, 1),
    "typeBone": integer(0, 1),
    **{key: integer(0, 999999) for key in ("skinId", "detailId", "sunburnId", "nipId", "underhairId")},
    **{key: number() for key in ("detailPower", "skinGlossPower", "nipGlossPower", "areolaSize", "nailGlossPower")},
    **{key: vector(4) for key in ("skinMainColor", "skinSubColor", "sunburnColor", "nipColor", "underhairColor", "nailColor")},
    "paintId": vector(2, integer(0, 999999)),
    "paintLayoutId": vector(2, integer(0, 999999)),
    "paintColor": vector(8),
    "paintLayout": vector(8),
    "drawAddLine": BOOL,
}
ABMX = {
    "boneName": string("Exact body bone name.", maxLength=128),
    "scale": vector(3, number(0.75, 1.25)),
    "length": number(0.8, 1.2),
    "position": vector(3, number(-0.05, 0.05)),
    "rotation": vector(3, number(-15, 15)),
    "coordinateSpecific": {"type": "boolean", "const": False},
}
ANATOMY = object_schema(
    {
        "nativeBody": object_schema(NATIVE_BODY, NATIVE_BODY),
        "abmxResidual": dict(
            type="array",
            minItems=1,
            maxItems=64,
            items=object_schema(ABMX, ("boneName", "scale", "length", "position", "rotation")),
        ),
    },
    **needs_any("nativeBody", "abmxResidual"),
)
me(
    "anatomy_set",
    "maker-anatomy-set",
    "Apply a native body snapshot or card-wide ABMX residuals using the current state digest.",
    dict(
        STATE_GUARDS,
        expectedNativeAnatomyDigest=string("stateDigest from me_anatomy_get."),
        nativeAnatomy=ANATOMY,
    ),
    ("characterId", "expectedInventoryId", "expectedNativeAnatomyDigest", "nativeAnatomy"),
)


def valid(value, schema):
    """Validate the JSON Schema keywords used by this server's tool definitions."""
    kind = schema.get("type")
    types = {
        "object": (dict,),
        "array": (list,),
        "string": (str,),
        "boolean": (bool,),
        "integer": (int,),
        "number": (int, float),
    }
    if kind and type(value) not in types[kind]:
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if "not" in schema and valid(value, schema["not"]):
        return False
    if "anyOf" in schema and not any(valid(value, variant) for variant in schema["anyOf"]):
        return False
    if "oneOf" in schema and sum(valid(value, variant) for variant in schema["oneOf"]) != 1:
        return False
    if isinstance(value, dict):
        if set(schema.get("required", ())) - value.keys():
            return False
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and value.keys() - properties.keys():
            return False
        dependencies = schema.get("dependentRequired", {})
        return all(set(dependencies.get(key, ())) <= value.keys() for key in value) and all(
            valid(value[key], item) for key, item in properties.items() if key in value
        )
    if isinstance(value, str):
        return (
            schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", math.inf)
            and ("pattern" not in schema or re.search(schema["pattern"], value) is not None)
        )
    if isinstance(value, list):
        return (
            schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", math.inf)
            and (not schema.get("uniqueItems") or all(item not in value[:i] for i, item in enumerate(value)))
            and all(valid(item, schema.get("items", {})) for item in value)
        )
    if type(value) in (int, float):
        return schema.get("minimum", -math.inf) <= value <= schema.get("maximum", math.inf)
    return True


def validate_arguments(name, arguments, schema):
    if not isinstance(arguments, dict):
        raise ValueError(f"{name} requires an arguments object")
    missing = set(schema["required"]) - arguments.keys()
    unknown = arguments.keys() - schema["properties"].keys()
    if missing:
        raise ValueError("Missing argument(s): " + ", ".join(sorted(missing)))
    if unknown:
        raise ValueError("Unknown argument(s): " + ", ".join(sorted(unknown)))
    invalid = [key for key, value in arguments.items() if not valid(value, schema["properties"][key])]
    if invalid:
        raise ValueError("Invalid argument(s): " + ", ".join(sorted(invalid)))
    if not valid(arguments, schema):
        raise ValueError(f"{name} arguments do not match the required field combination")


def detect_game():
    if os.name != "nt":
        raise RuntimeError("Automatic process detection requires Windows. Pass game='kk' and game_root explicitly.")
    result = subprocess.run(
        ["tasklist.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        check=True,
        timeout=10,
        text=True,
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    running = {
        PROCESS_NAMES[row[0].casefold()]
        for row in csv.reader(result.stdout.splitlines())
        if row and row[0].casefold() in PROCESS_NAMES
    }
    if "kk" not in running:
        raise RuntimeError("Koikatu.exe is not running. Start Koikatsu (KK) or pass game='kk' with game_root.")
    return "kk"


def run_tool(name, arguments):
    tool = TOOLS[name]
    validate_arguments(name, arguments, tool.schema)
    fields = dict(arguments)
    game = fields.pop("game", "auto")
    if game == "auto":
        game = detect_game()
    root = fields.pop("game_root", maker_control.default_game_root())
    action = tool.action
    timeout = fields.pop("timeout", 120 if action == "zipmod-reload" else 30)
    if tool.backend == "maker":
        if action == "save-card":
            fields.setdefault("portrait", "preserve")
        return maker_control.call(root, action, fields, timeout=timeout, game=game)

    session = me_control.Session(me_control.control_root(root), timeout=timeout)
    if action == "set-texture-st":
        action = "set-texture-" + fields.pop("component")
    if action in me_control.PLANNED_ACTIONS:
        return session.guarded_call(action, fields)
    if action in {"maker-anatomy-set", "maker-body-render-set"}:
        fields["expectedTargetCount"] = 1
    if action == "maker-body-render-set":
        for key, prefix in (("skinMainColor", "skinMain"), ("skinSubColor", "skinSub")):
            if key in fields:
                fields["set" + prefix[0].upper() + prefix[1:] + "Color"] = True
                for channel, value in zip("RGBA", fields.pop(key)):
                    fields[prefix + channel] = value
        if "skinGlossPower" in fields:
            fields["setSkinGlossPower"] = True
    return session.call(action, fields)


class ProtocolError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Server:
    def __init__(self):
        self.protocol = None
        self.initialized = False

    def request(self, method, params):
        if method == "ping":
            return {}
        if method == "initialize":
            if self.protocol:
                raise ProtocolError(-32600, "Server already initialized")
            version = params.get("protocolVersion")
            client = params.get("clientInfo")
            if (
                not isinstance(version, str)
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(client, dict)
                or not all(isinstance(client.get(key), str) for key in ("name", "version"))
            ):
                raise ProtocolError(-32602, "initialize requires protocolVersion, capabilities and clientInfo")
            self.protocol = version if version in PROTOCOLS else PROTOCOLS[0]
            return dict(
                protocolVersion=self.protocol,
                capabilities={"tools": {"listChanged": False}},
                serverInfo={"name": "openkk-maker-me", "version": VERSION},
            )
        if method not in {"tools/list", "tools/call"}:
            raise ProtocolError(-32601, "Method not found")
        if not self.initialized:
            raise ProtocolError(-32002, "Server is not initialized")
        if method == "tools/list":
            return {
                "tools": [
                    dict(name=name, description=tool.description, inputSchema=tool.schema)
                    for name, tool in TOOLS.items()
                ]
            }
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            raise ProtocolError(-32602, "Unknown tool name")
        try:
            result = run_tool(name, params.get("arguments", {}))
            return self.tool_result(result)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
            receipt = getattr(error, "response", None)
            return self.tool_result(dict(receipt or {}, error=str(error)), failed=True)

    def tool_result(self, value, *, failed=False):
        result = {
            "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, allow_nan=False)}],
            "isError": failed,
        }
        if self.protocol in PROTOCOLS[:2]:
            result["structuredContent"] = value
        return result

    def message(self, document):
        if not isinstance(document, dict) or document.get("jsonrpc") != "2.0" or not isinstance(document.get("method"), str):
            return rpc_error(None, -32600, "Invalid JSON-RPC request")
        method = document["method"]
        if "id" not in document:
            if method == "notifications/initialized" and self.protocol:
                self.initialized = True
            return None
        request_id = document["id"]
        if type(request_id) not in (str, int):
            return rpc_error(None, -32600, "Invalid request ID")
        params = document.get("params", {})
        if not isinstance(params, dict):
            return rpc_error(request_id, -32602, "params must be an object")
        try:
            return dict(jsonrpc="2.0", id=request_id, result=self.request(method, params))
        except ProtocolError as error:
            return rpc_error(request_id, error.code, str(error))
        except Exception as error:
            print(f"{method}: {error}", file=sys.stderr, flush=True)
            return rpc_error(request_id, -32603, "Internal error")


def rpc_error(request_id, code, message):
    return dict(jsonrpc="2.0", id=request_id, error=dict(code=code, message=message))


def reject_constant(token):
    raise ValueError("Invalid JSON constant: " + token)


def main():
    server = Server()
    for line in sys.stdin.buffer:
        try:
            document = json.loads(line.decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, UnicodeDecodeError):
            reply = rpc_error(None, -32700, "Parse error")
        else:
            reply = server.message(document)
        if reply is not None:
            sys.stdout.buffer.write((json.dumps(reply, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
