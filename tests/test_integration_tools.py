"""能力矩阵驱动构建、验证和发布说明的契约测试。"""

from __future__ import annotations

import shlex
import unittest
from pathlib import Path

from tools.build import CONTRACT, PROFILE_VERSIONS, ROOT, profile_artifacts
from tools.capabilities import existing_build_targets, unverified_capabilities
from tools.release import _asset_name, _release_notes


class IntegrationToolsTests(unittest.TestCase):
    def test_firmware_profiles_come_from_capability_matrix(self) -> None:
        self.assertEqual(
            set(PROFILE_VERSIONS),
            {"selftest", "camera", "interrupt", "boot", "storage", "hardware"},
        )
        for profile in PROFILE_VERSIONS:
            with self.subTest(profile=profile):
                artifacts = profile_artifacts(profile)
                self.assertTrue(artifacts["image"].endswith(".efw"))
                self.assertTrue(artifacts["manifest"].endswith(".json"))

    def test_enabled_targets_have_runnable_commands(self) -> None:
        for identifier, target in existing_build_targets(CONTRACT):
            with self.subTest(target=identifier):
                command = shlex.split(target["command"])
                self.assertEqual(command[0], "python")
                self.assertTrue(command[1].startswith("tools/"))
                self.assertTrue((ROOT / command[1]).is_file())

    def test_release_notes_list_every_unverified_capability(self) -> None:
        notes = _release_notes()
        self.assertIn("## 未验证能力", notes)
        for capability in unverified_capabilities(CONTRACT):
            with self.subTest(capability=capability["id"]):
                self.assertIn(f"`{capability['id']}`", notes)

    def test_candidate_package_is_enabled_and_verifiable(self) -> None:
        candidate = CONTRACT["build_targets"]["candidate-package"]
        self.assertEqual(candidate["state"], "existing")
        self.assertEqual(candidate["command"], "python tools/candidate.py")
        self.assertEqual(
            set(candidate["outputs"]),
            {
                "build/candidate/candidate.json",
                "build/candidate/SHA256SUMS",
                "build/candidate/payload.efw",
                "build/candidate/simulation.json",
                "build/candidate/WARNING.txt",
            },
        )

    def test_release_asset_names_are_unique(self) -> None:
        names = [
            _asset_name(Path(name).relative_to("build"))
            for _identifier, target in existing_build_targets(CONTRACT)
            for name in target["outputs"]
        ]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
