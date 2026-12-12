"""Run the real stdio KK-only Legacy V1 MCP server against temporary KK Maker and ME queues."""

from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

from jsonschema import Draft202012Validator

SERVER = Path(__file__).with_name("kkchara_maker_me_mcp.py")
PROTOCOL = "2025-11-25"
MAKER_CMD = "kkchara.live-maker-command.v1"
MAKER_RES = "kkchara.live-maker-response.v1"
ME_CMD = "kkme.wearable-controller.command.v1"
ME_RES = "kkme.wearable-controller.response.v1"
MATERIAL = "cha-ffffff85/clothing-06/m000"
INVENTORY = "inv-" + "a" * 24
ACTOR = "chaF_001"
POSE_ID = "0:0"
POSE_HASH = "b" * 64
MAKER_NAMES = """status camera_get camera_set capture load_card save_card coordinate clothes_state pose_list pose_get pose_set zipmod_reload"""
ME_NAMES = """inventory resolve set_color set_float set_keyword set_render_queue set_renderer set_shader set_texture
              set_texture_st export_texture reset_property reset_renderer revert_last anatomy_get anatomy_set
              body_render_get body_render_set"""
GUARDS = {"expectedInventoryId", "expectedSelectionDigest", "expectedTargetCount"}


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


class Rpc:
    def __init__(self, cwd):
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(SERVER)],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.received = queue.Queue()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        self.identifier = 0

    def read(self):
        for line in self.process.stdout:
            self.received.put(line)

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method, params=None):
        self.identifier += 1
        message = dict(jsonrpc="2.0", id=self.identifier, method=method)
        if params is not None:
            message["params"] = params
        self.send(message)
        response = json.loads(self.received.get(timeout=8))
        assert response["jsonrpc"] == "2.0" and response["id"] == self.identifier, response
        return response

    def initialize(self):
        response = self.request(
            "initialize",
            {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1.0"}},
        )
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return response["result"]

    def tool(self, name, **arguments):
        result = self.request("tools/call", dict(name=name, arguments=arguments))["result"]
        value = json.loads(result["content"][0]["text"])
        assert value == result["structuredContent"]
        return result["isError"], value

    def close(self):
        self.process.stdin.close()
        try:
            code = self.process.wait(timeout=8)
            assert code == 0, self.process.stderr.read()
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        finally:
            self.reader.join(timeout=1)
            self.process.stdout.close()
            self.process.stderr.close()


class FakeKKGame:
    def __init__(self, root, executor):
        self.root = root
        self.home = root / "UserData/KKChara"
        self.maker = self.home / "live/maker"
        self.me = self.home / "me-wearable-controller-v001"
        for directory in (self.maker / "requests", self.maker / "responses", self.me / "responses"):
            directory.mkdir(parents=True)
        self.corrupt_texture = False
        self.commands = []
        self.stopped = threading.Event()
        self.worker = executor.submit(self.run)

    @property
    def route(self):
        return {"game": "kk", "game_root": str(self.root), "timeout": 3}

    def close(self):
        self.stopped.set()
        self.worker.result(timeout=2)

    def run(self):
        while not self.stopped.wait(0.01):
            for kind, root, handle in (("maker", self.maker, self.maker_reply), ("me", self.me, self.me_reply)):
                paths = [root / "command.json"] if kind == "me" else list((root / "requests").glob("*.json"))
                for path in paths:
                    if not path.is_file():
                        continue
                    command = json.loads(path.read_text(encoding="utf-8"))
                    path.unlink()
                    self.commands.append((kind, command))
                    response = handle(command)
                    identifier = command.get("requestId") or command["commandId"]
                    receipt = root / "responses" / (identifier + ".json")
                    if kind == "me" and command["action"] == "inventory":
                        receipt.write_text("{", encoding="utf-8")
                        time.sleep(0.05)
                    write_json(receipt, response)

    def maker_reply(self, command):
        assert command["schema"] == MAKER_CMD
        assert str(uuid.UUID(command["requestId"])) == command["requestId"]
        assert abs((dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(command["createdAtUtc"])).total_seconds()) < 5
        action = command["action"]
        capabilities = [
            "status", "camera-get", "camera-set", "capture", "save-card", "load-card",
            "coordinate", "clothes-state", "pose-list", "pose-get", "pose-set", "zipmod-reload",
        ]
        response = dict(
            schema=MAKER_RES,
            requestId=command["requestId"],
            action=action,
            status="ok",
            serviceVersion="0.19.0",
            capabilities=capabilities,
            character=ACTOR,
            characterFullname="Fixture Character",
            characterInstanceId=-123,
            cameraInstanceId=42,
            coordinate=2,
            target=[0.0, 1.0, 0.0],
            rotation=[0.0, 180.0, 0.0],
            direction=[0.0, 0.0, -2.0],
            fieldOfView=23.0,
        )
        if action not in {"status", "camera-get", "pose-list", "pose-get"}:
            assert command["character"] == ACTOR
            assert command["expectedCameraInstanceId"] == 42
            assert command["expectedCharacterFullname"] == "Fixture Character"
            if command["expectedCharacterInstanceId"] != -123:
                return dict(response, status="error", message="Character instance changed")
        if action == "pose-list":
            response["poseCatalogSha256"] = POSE_HASH
            response["poses"] = [
                dict(id=POSE_ID, label="Standing 1", bundle="custom/custompose.unity3d", asset="custom_pose", state="Stand_00_00", index=0)
            ]
        elif action == "pose-get":
            response["poseCatalogSha256"] = POSE_HASH
            response["pose"] = dict(id=POSE_ID, label="Standing 1", state="Stand_00_00", index=0)
            response["normalizedTime"] = 0.0
        elif action == "pose-set":
            assert command["poseId"] == POSE_ID and command["expectedPoseCatalogSha256"] == POSE_HASH
            response["pose"] = dict(id=POSE_ID, label="Standing 1", state="Stand_00_00", index=0)
        elif action == "clothes-state":
            assert command["clothesKind"] == 0 and command["clothesState"] == 1
            response["clothesStates"] = [1, 0, 0, 0, 0, 0, 0, 0, 0]
            response["shoesType"] = 0
        elif action == "capture":
            out = Path(command["path"])
            out.write_bytes(b"Synthetic PNG capture")
            response.update(outputPath=str(out), sha256=hash_file(out).upper(), width=1600, height=900)
        elif action == "zipmod-reload":
            response["zipmodReload"] = {"commitSucceeded": True, "refreshCompleted": True, "updated": 1}
        elif action == "load-card":
            assert hash_file(Path(command["path"])) == command["expectedSha256"]
            response["nativeLoadInvoked"] = True
        return response

    def me_reply(self, command):
        assert command["schema"] == ME_CMD and str(uuid.UUID(command["commandId"])) == command["commandId"]
        action = command["action"]
        response = dict(
            schema=ME_RES,
            commandId=command["commandId"],
            action=action,
            success=True,
            inventoryId=INVENTORY,
            bridgeVersion="0.8.4",
        )
        if action == "inventory":
            response["characters"] = [{"characterId": "cha-ffffff85", "name": ACTOR}]
            return response
        planned = command["plannedAction"] if action == "resolve" else action
        assert command["materialId"] == MATERIAL and command["characterId"] == "cha-ffffff85"
        assert command["propertyName"] == ("Color" if planned == "set-color" else "MainTex")
        signature = f"{INVENTORY}|{planned}|{command.get('propertyType', '')}|{command['propertyName']}|{MATERIAL}"
        digest = "sel-" + hashlib.sha256(signature.encode("utf-8")).hexdigest()[:24]
        response["selection"] = dict(
            plannedAction=planned,
            targetCount=1,
            selectionDigest=digest,
            targetDomain="material",
            targetIds=[MATERIAL],
        )
        if action != "resolve":
            assert (command["expectedInventoryId"], command["expectedSelectionDigest"], command["expectedTargetCount"]) == (
                INVENTORY,
                digest,
                1,
            )
        if action == "set-color":
            assert (command["colorR"], command["colorG"], command["colorB"], command["colorA"]) == (0.1, 0.2, 0.3, 0.9)
        if action == "set-texture":
            staged = Path(command["texturePath"])
            assert staged.is_relative_to(self.me.resolve() / "texture_staging"), staged
            assert staged.name == command["textureSha256"] + ".png"
            assert hash_file(staged) == command["textureSha256"].lower()
            assert staged.read_bytes() == b"Synthetic PNG bytes"
        if action in {"set-color", "set-texture"}:
            response["mutation"] = dict(transactionId="txn-fixture", targetCount=1)
        if action == "export-texture":
            assert command["textureColorSpace"] == "srgb"
            directory = self.me / "texture_exports" / command["commandId"]
            directory.mkdir(parents=True)
            png = directory / "texture-000.png"
            png.write_bytes(b"Synthetic runtime PNG")
            manifest = directory / "manifest.json"
            export = dict(
                schema="kkme.texture-export.v1",
                directory=str(directory),
                manifestPath=str(manifest),
                bindings=[dict(path=str(png), sha256="0" * 64 if self.corrupt_texture else hash_file(png))],
            )
            write_json(manifest, export)
            response["textureExport"] = export
        return response


class MakerMeMcpTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="openkk-mcp-")
        self.addCleanup(work.cleanup)
        self.work = Path(work.name).resolve()
        self.rpc = Rpc(self.work)
        self.addCleanup(self.rpc.close)

    def make_game(self):
        executor = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(executor.shutdown)
        game = FakeKKGame(self.work / "kk", executor)
        self.addCleanup(game.close)
        return game

    def success(self, name, **arguments):
        failed, data = self.rpc.tool(name, **arguments)
        self.assertFalse(failed, data)
        return data

    def test_initialize_ping_and_tool_schemas(self):
        self.assertEqual(self.rpc.request("ping")["result"], {})
        self.assertIn("error", self.rpc.request("tools/list"))
        hello = self.rpc.initialize()
        self.assertEqual(hello["protocolVersion"], PROTOCOL)
        self.assertIn("tools", hello["capabilities"])
        tools = self.rpc.request("tools/list")["result"]["tools"]
        expected = {"maker_" + name for name in MAKER_NAMES.split()} | {"me_" + name for name in ME_NAMES.split()}
        self.assertEqual(len(tools), len(expected))
        self.assertEqual({tool["name"] for tool in tools}, expected)
        schemas = {tool["name"]: tool["inputSchema"] for tool in tools}
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
            self.assertFalse(schema["additionalProperties"])
            self.assertLessEqual(set(schema["required"]), schema["properties"].keys())
            self.assertEqual(schema["properties"]["game"]["enum"], ["auto", "kk"])
        self.assertEqual(schemas["me_resolve"]["required"], ["plannedAction"])
        self.assertEqual(set(schemas["me_set_color"]["required"]), GUARDS | {"propertyName", "colorR", "colorG", "colorB"})
        self.assertEqual(
            set(schemas["me_export_texture"]["required"]),
            GUARDS | {"characterId", "materialId", "propertyName", "textureColorSpace"},
        )
        self.assertEqual(set(schemas["me_set_texture"]["required"]), GUARDS | {"propertyName", "texturePath"})
        self.assertEqual(self.rpc.request("tools/call", {"name": "missing"})["error"]["code"], -32602)

    def test_kk_maker_queue_pose_clothes_capture_reload_and_guard(self):
        self.rpc.initialize()
        kk = self.make_game()
        state = self.success("maker_status", **kk.route)
        self.assertEqual(state["characterInstanceId"], -123)

        poses = self.success("maker_pose_list", **kk.route)
        self.assertEqual(poses["poseCatalogSha256"], POSE_HASH)
        applied = self.success("maker_pose_set", **kk.route, poseId=POSE_ID)
        self.assertEqual(applied["pose"]["id"], POSE_ID)

        half_off = self.success("maker_clothes_state", **kk.route, clothesKind=0, clothesState=1)
        self.assertEqual(half_off["clothesStates"][0], 1)

        shot = self.work / "capture-test.png"
        cap = self.success("maker_capture", **kk.route, path=str(shot), framing="head", useBackground=False)
        self.assertEqual(cap["sha256"].lower(), hash_file(shot))

        self.assertTrue(self.success("maker_zipmod_reload", **kk.route)["zipmodReload"]["commitSucceeded"])

        card = self.work / "input-fixture.png"
        card.write_bytes(b"Synthetic card request fixture")
        self.assertTrue(self.success("maker_load_card", **kk.route, path=str(card))["nativeLoadInvoked"])

        failed, error = self.rpc.tool("maker_load_card", **kk.route, path=str(card), expectedCharacterInstanceId=-99)
        self.assertTrue(failed)
        self.assertIn("Character instance changed", error["message"])

    def test_kk_me_wire_sha_and_selection_guards(self):
        self.rpc.initialize()
        kk = self.make_game()
        texture = self.work / "texture.png"
        texture.write_bytes(b"Synthetic PNG bytes")
        inventory = self.success("me_inventory", **kk.route)
        self.assertEqual(inventory["inventoryId"], INVENTORY)
        for tool, action, property_name, extra in (
            ("me_set_color", "set-color", "Color", dict(colorR=0.1, colorG=0.2, colorB=0.3, colorA=0.9)),
            ("me_export_texture", "export-texture", "MainTex", dict(textureColorSpace="srgb")),
            ("me_set_texture", "set-texture", "MainTex", dict(texturePath=str(texture))),
        ):
            selectors = dict(characterId="cha-ffffff85", materialId=MATERIAL, propertyName=property_name)
            receipt = self.success("me_resolve", **kk.route, **selectors, plannedAction=action)
            guard = dict(
                expectedInventoryId=receipt["inventoryId"],
                expectedSelectionDigest=receipt["selection"]["selectionDigest"],
                expectedTargetCount=1,
            )
            if action == "set-color":
                bad = dict(guard, expectedSelectionDigest="sel-" + "0" * 24)
                failed, error = self.rpc.tool(tool, **kk.route, **selectors, **bad, **extra)
                self.assertTrue(failed)
                self.assertIn("expectedSelectionDigest", error["error"])
                self.assertFalse(any(command["action"] == "set-color" for _, command in kk.commands))
            if action == "set-texture":
                failed, error = self.rpc.tool(tool, **kk.route, **selectors, **guard, **extra, textureSha256="0" * 64)
                self.assertTrue(failed)
                self.assertIn("Input texture SHA-256", error["error"])
            response = self.success(tool, **kk.route, **selectors, **guard, **extra)
            if action == "export-texture":
                self.assertEqual(
                    response["textureExport"]["bindings"][0]["sha256"],
                    hashlib.sha256(b"Synthetic runtime PNG").hexdigest(),
                )
                kk.corrupt_texture = True
                failed, error = self.rpc.tool(tool, **kk.route, **selectors, **guard, **extra)
                self.assertTrue(failed)
                self.assertIn("texture checksum", error["error"])
            else:
                self.assertEqual(response["mutation"]["transactionId"], "txn-fixture")


if __name__ == "__main__":
    unittest.main()
