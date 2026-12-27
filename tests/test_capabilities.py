"""统一能力契约、引用和发布门测试。"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from tools.capabilities import (
    ROOT,
    CapabilityContractError,
    evaluate_release_gate,
    load_contract,
    validate_contract,
)

REQUIRED_CAPABILITY_FIELDS = {
    "id",
    "title",
    "status",
    "profile",
    "modules",
    "build_targets",
    "tests",
    "evidence",
    "acceptance",
    "blocks_flash",
    "depends_on",
}


class CapabilityContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = load_contract()

    def test_contract_validates(self) -> None:
        self.assertEqual(validate_contract(self.contract, root=ROOT), self.contract)

    def test_schema_declares_required_capability_fields(self) -> None:
        schema = json.loads((ROOT / "schema" / "capabilities.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertTrue(REQUIRED_CAPABILITY_FIELDS <= set(schema["$defs"]["capability"]["required"]))
        self.assertEqual(set(self.contract["status_definitions"]), {"implemented", "simulated", "partial", "planned", "blocked"})

    def test_ids_and_required_fields_are_unique_and_complete(self) -> None:
        capabilities = self.contract["capabilities"]
        identifiers = [item["id"] for item in capabilities]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        for capability in capabilities:
            with self.subTest(capability=capability["id"]):
                self.assertTrue(REQUIRED_CAPABILITY_FIELDS <= capability.keys())
                self.assertTrue(capability["tests"])
                self.assertTrue(capability["evidence"])
                self.assertTrue(capability["acceptance"])
                self.assertEqual(set(capability["modules"]), {"firmware", "emulator", "protocol"})

    def test_profile_target_and_dependency_references_resolve(self) -> None:
        identifiers = {item["id"] for item in self.contract["capabilities"]}
        for capability in self.contract["capabilities"]:
            with self.subTest(capability=capability["id"]):
                self.assertTrue(set(capability["profile"]) <= self.contract["profiles"].keys())
                self.assertTrue(set(capability["build_targets"]) <= self.contract["build_targets"].keys())
                self.assertTrue(set(capability["depends_on"]) <= identifiers)

    def test_present_references_exist(self) -> None:
        for capability in self.contract["capabilities"]:
            for layer, modules in capability["modules"].items():
                for module in modules:
                    path = module if isinstance(module, str) else module["path"]
                    state = "present" if isinstance(module, str) and (ROOT / path).is_file() else module.get("state", "planned") if isinstance(module, dict) else "planned"
                    if state == "present":
                        with self.subTest(capability=capability["id"], layer=layer, path=path):
                            self.assertTrue((ROOT / path).is_file())
            for test in capability["tests"]:
                if test["state"] == "present":
                    with self.subTest(capability=capability["id"], test=test["id"]):
                        self.assertTrue((ROOT / test["path"]).is_file())
            for evidence in capability["evidence"]:
                if evidence["state"] == "present":
                    with self.subTest(capability=capability["id"], evidence=evidence["id"]):
                        self.assertTrue((ROOT / evidence["path"]).is_file())

    def test_requested_domains_are_covered(self) -> None:
        prefixes = {item["id"].split(".", 1)[0] for item in self.contract["capabilities"]}
        self.assertTrue(
            {
                "boot",
                "exception",
                "multicore",
                "storage",
                "text",
                "capture",
                "camera",
                "hardware",
                "usb",
                "wifi",
                "nand",
                "recovery",
                "candidate",
            }
            <= prefixes
        )

    def test_blocked_hardware_capabilities_require_evidence_and_block_flash(self) -> None:
        expected = {
            "storage.sd-controller",
            "hardware.sensor",
            "hardware.isp",
            "hardware.af",
            "hardware.jpeg",
            "hardware.lens",
            "usb.device",
            "wifi.device",
            "nand.controller",
            "multicore.hardware-release",
        }
        blocked = {item["id"]: item for item in self.contract["capabilities"] if item["status"] == "blocked"}
        self.assertEqual(set(blocked), expected)
        for identifier, capability in blocked.items():
            with self.subTest(capability=identifier):
                self.assertTrue(capability["blocks_flash"])
                self.assertEqual(capability["blockers"][0]["code"], "evidence-missing")
                hardware_evidence = [item for item in capability["evidence"] if item["kind"] == "hardware-evidence"]
                self.assertTrue(hardware_evidence)
                self.assertTrue(all(item["state"] == "missing" for item in hardware_evidence))
                self.assertTrue(all(item["requirements"] for item in hardware_evidence))

    def test_three_release_gates_have_current_expected_results(self) -> None:
        gates = self.contract["release_gates"]
        self.assertEqual([gate["level"] for gate in gates], [1, 2, 3])
        first = evaluate_release_gate(self.contract, 1)
        second = evaluate_release_gate(self.contract, 2)
        third = evaluate_release_gate(self.contract, 3)
        self.assertTrue(first["passed"])
        self.assertFalse(second["passed"])
        self.assertFalse(third["passed"])
        self.assertEqual(first["produces"], {"hardware_verified": False, "flash_ready": False})
        self.assertEqual(second["produces"], {"hardware_verified": False, "flash_ready": False})
        self.assertEqual(third["produces"], {"hardware_verified": True, "flash_ready": True})

    def test_lower_gates_never_authorize_flash(self) -> None:
        for gate in self.contract["release_gates"]:
            if gate["level"] < 3:
                with self.subTest(gate=gate["id"]):
                    self.assertFalse(gate["allows_flash"])
                    self.assertFalse(gate["produces"]["hardware_verified"])
                    self.assertFalse(gate["produces"]["flash_ready"])
        self.assertEqual(
            self.contract["release_policy"],
            {
                "hardware_verified": False,
                "flash_ready": False,
                "reason": "当前仅有开发模拟器与静态证据，未进行受控实机验证。",
            },
        )

    def test_duplicate_capability_id_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        payload["capabilities"].append(deepcopy(payload["capabilities"][0]))
        with self.assertRaisesRegex(CapabilityContractError, "id 重复"):
            validate_contract(payload, root=ROOT)

    def test_missing_required_field_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        del payload["capabilities"][0]["evidence"]
        with self.assertRaisesRegex(CapabilityContractError, "缺少字段 evidence"):
            validate_contract(payload, root=ROOT)

    def test_unknown_profile_reference_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        payload["capabilities"][0]["profile"].append("missing-profile")
        with self.assertRaisesRegex(CapabilityContractError, "未知 profile"):
            validate_contract(payload, root=ROOT)

    def test_unknown_dependency_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        payload["capabilities"][0]["depends_on"].append("missing.capability")
        with self.assertRaisesRegex(CapabilityContractError, "未知能力"):
            validate_contract(payload, root=ROOT)

    def test_dependency_cycle_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        payload["capabilities"][0]["depends_on"] = ["protocol.emfw"]
        with self.assertRaisesRegex(CapabilityContractError, "依赖存在环"):
            validate_contract(payload, root=ROOT)

    def test_blocked_capability_without_blocker_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        capability = next(item for item in payload["capabilities"] if item["id"] == "hardware.sensor")
        del capability["blockers"]
        with self.assertRaisesRegex(CapabilityContractError, "必须列出 blockers"):
            validate_contract(payload, root=ROOT)

    def test_present_missing_path_is_rejected(self) -> None:
        payload = deepcopy(self.contract)
        capability = next(item for item in payload["capabilities"] if item["id"] == "protocol.emfw")
        capability["tests"][0]["path"] = "tests/does-not-exist.py"
        with self.assertRaisesRegex(CapabilityContractError, "测试文件不存在"):
            validate_contract(payload, root=ROOT)

    def test_implemented_capability_requires_present_test(self) -> None:
        payload = deepcopy(self.contract)
        capability = next(item for item in payload["capabilities"] if item["id"] == "protocol.emfw")
        for test in capability["tests"]:
            test["state"] = "planned"
        with self.assertRaises(CapabilityContractError):
            validate_contract(payload, root=ROOT)


if __name__ == "__main__":
    unittest.main()
