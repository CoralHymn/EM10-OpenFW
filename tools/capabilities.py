"""加载、验证和评估 EM10-OpenFW 能力契约。"""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path, PurePosixPath
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "capabilities.json"
SCHEMA_PATH = ROOT / "schema" / "capabilities.schema.json"
STATUSES = {"implemented", "simulated", "partial", "planned", "blocked"}


class CapabilityContractError(ValueError):
    """能力契约无效。"""


def load_contract(path: Path | None = None) -> dict[str, Any]:
    source = path or CONTRACT_PATH
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CapabilityContractError(f"无法读取能力契约 {source}：{error}") from error
    if not isinstance(payload, dict):
        raise CapabilityContractError("能力契约顶层必须是 JSON 对象")
    return payload


def existing_build_targets(payload: dict[str, Any] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """返回能力矩阵中已启用的构建与验证 target。"""

    payload = load_contract() if payload is None else payload
    return [
        (identifier, target)
        for identifier, target in payload["build_targets"].items()
        if target["state"] == "existing"
    ]


def unverified_capabilities(payload: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """返回尚未通过开发验证的能力，供审计和发布说明使用。"""

    payload = load_contract() if payload is None else payload
    return [
        capability
        for capability in payload["capabilities"]
        if capability["status"] not in {"implemented", "simulated"}
    ]


def _relative_path(root: Path, value: str, label: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value:
        raise CapabilityContractError(f"{label} 必须使用 POSIX 相对路径")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise CapabilityContractError(f"{label} 不能是绝对路径或包含 ..：{value}")
    return root.joinpath(*path.parts)


def _module_state(root: Path, module: str | dict[str, Any], label: str) -> tuple[str, str]:
    if isinstance(module, str):
        path = module
        state = "present" if _relative_path(root, path, label).exists() else "planned"
        return path, state
    if not isinstance(module, dict):
        raise CapabilityContractError(f"{label} 必须是路径或模块对象")
    path = module.get("path")
    state = module.get("state")
    if not isinstance(path, str) or state not in {"present", "planned"}:
        raise CapabilityContractError(f"{label} 缺少有效 path/state")
    if not isinstance(module.get("role"), str) or not module["role"]:
        raise CapabilityContractError(f"{label} 缺少 role")
    _relative_path(root, path, label)
    return path, state


def _case_exists(path: Path, case: str) -> bool:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError):
        return False
    parts = case.split(".")
    if len(parts) < 2:
        return any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == parts[0] for node in tree.body)
    class_name, *method_parts = parts
    class_node = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == class_name
        ),
        None,
    )
    if class_node is None:
        return False
    if len(method_parts) == 1:
        return any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == method_parts[0]
            for node in class_node.body
        )
    return False


def _check_unique_ids(items: list[dict[str, Any]], label: str, problems: list[str]) -> None:
    seen: set[str] = set()
    for item in items:
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier:
            problems.append(f"{label} 缺少有效 id")
            continue
        if identifier in seen:
            problems.append(f"{label} id 重复：{identifier}")
        seen.add(identifier)


def _check_dependencies(capabilities: list[dict[str, Any]], problems: list[str]) -> None:
    identifiers = {item.get("id") for item in capabilities}
    graph: dict[str, list[str]] = {}
    for capability in capabilities:
        identifier = capability.get("id")
        dependencies = capability.get("depends_on")
        if not isinstance(dependencies, list):
            problems.append(f"{identifier} depends_on 必须是数组")
            continue
        graph[identifier] = []
        for dependency in dependencies:
            if dependency not in identifiers:
                problems.append(f"{identifier} 引用未知能力 {dependency}")
            elif dependency == identifier:
                problems.append(f"{identifier} 不能依赖自身")
            else:
                graph[identifier].append(dependency)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(identifier: str) -> None:
        if identifier in visiting:
            problems.append(f"能力依赖存在环：{identifier}")
            return
        if identifier in visited:
            return
        visiting.add(identifier)
        for dependency in graph.get(identifier, []):
            visit(dependency)
        visiting.remove(identifier)
        visited.add(identifier)

    for identifier in graph:
        visit(identifier)


def _selected_capabilities(
    payload: dict[str, Any], gate: dict[str, Any]
) -> list[dict[str, Any]]:
    capabilities = payload["capabilities"]
    if "capability_ids" in gate:
        selected = set(gate["capability_ids"])
        return [item for item in capabilities if item["id"] in selected]
    return [item for item in capabilities if item.get(gate["capability_selector"]["field"]) == gate["capability_selector"]["equals"]]


def evaluate_release_gate(payload: dict[str, Any], level: int) -> dict[str, Any]:
    """按契约中的能力状态、测试和证据计算发布门结果。"""

    gate = next((item for item in payload.get("release_gates", []) if item.get("level") == level), None)
    if gate is None:
        raise CapabilityContractError(f"未定义发布门 L{level}")
    blocked_by: list[dict[str, str]] = []
    for capability in _selected_capabilities(payload, gate):
        identifier = capability["id"]
        if level == 1:
            ready = capability["status"] in {"implemented", "simulated"}
        else:
            ready = capability["status"] == "implemented"
        if not ready:
            blocked_by.append({"id": identifier, "reason": f"状态为 {capability['status']}"})
            continue
        pending_tests = [test["id"] for test in capability["tests"] if test["state"] != "present"]
        if pending_tests:
            blocked_by.append({"id": identifier, "reason": "测试未全部完成"})
            continue
        present_evidence = [item for item in capability["evidence"] if item["state"] == "present"]
        if not present_evidence:
            blocked_by.append({"id": identifier, "reason": "缺少已存在证据"})
            continue
        if level == 3:
            missing_evidence = [item["id"] for item in capability["evidence"] if item["state"] != "present"]
            hardware_evidence = [
                item
                for item in present_evidence
                if item["kind"] == "hardware-evidence"
            ]
            if missing_evidence or not hardware_evidence:
                blocked_by.append({"id": identifier, "reason": "缺少完整实机验证证据"})
    return {
        "gate": gate["id"],
        "level": level,
        "passed": not blocked_by,
        "blocked_by": blocked_by,
        "produces": dict(gate["produces"]),
        "allows_flash": gate["allows_flash"],
    }


def validate_contract(
    payload: dict[str, Any] | None = None,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """验证能力契约及其仓库引用。"""

    payload = load_contract() if payload is None else payload
    root = ROOT if root is None else root
    problems: list[str] = []

    if not isinstance(payload, dict):
        raise CapabilityContractError("能力契约顶层必须是 JSON 对象")
    required = {
        "schema_version",
        "version",
        "device",
        "status_definitions",
        "release_policy",
        "profiles",
        "build_targets",
        "release_gates",
        "capabilities",
    }
    missing = sorted(required - payload.keys())
    if missing:
        problems.append(f"缺少顶层字段：{', '.join(missing)}")
    if payload.get("schema_version") != "1.0":
        problems.append("schema_version 必须为 1.0")
    if payload.get("version") != "0.1.0-dev":
        problems.append("version 必须为 0.1.0-dev")
    if set(payload.get("status_definitions", {})) != STATUSES:
        problems.append("status_definitions 必须完整定义五种状态")

    policy = payload.get("release_policy")
    if not isinstance(policy, dict):
        problems.append("release_policy 必须是对象")
    else:
        if not isinstance(policy.get("hardware_verified"), bool):
            problems.append("release_policy.hardware_verified 必须是布尔值")
        if not isinstance(policy.get("flash_ready"), bool):
            problems.append("release_policy.flash_ready 必须是布尔值")
        if not isinstance(policy.get("reason"), str) or not policy.get("reason"):
            problems.append("release_policy.reason 不能为空")

    profiles = payload.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        problems.append("profiles 必须是非空对象")
        profiles = {}
    targets = payload.get("build_targets")
    if not isinstance(targets, dict) or not targets:
        problems.append("build_targets 必须是非空对象")
        targets = {}

    for identifier, profile in profiles.items():
        if not isinstance(profile, dict):
            problems.append(f"profile {identifier} 必须是对象")
            continue
        if profile.get("state") not in {"existing", "planned"}:
            problems.append(f"profile {identifier} 状态无效")
        if profile.get("build_target") not in targets:
            problems.append(f"profile {identifier} 引用未知构建 target {profile.get('build_target')}")
        elif profile.get("state") == "existing" and targets[profile["build_target"]].get("state") != "existing":
            problems.append(f"profile {identifier} 的启用 target 尚未启用")
        if not isinstance(profile.get("description"), str) or not profile.get("description"):
            problems.append(f"profile {identifier} 缺少描述")

    for identifier, target in targets.items():
        if not isinstance(target, dict):
            problems.append(f"build target {identifier} 必须是对象")
            continue
        if target.get("state") not in {"existing", "planned"}:
            problems.append(f"build target {identifier} 状态无效")
        if target.get("kind") not in {"firmware", "emulator", "package"}:
            problems.append(f"build target {identifier} 类型无效")
        if target.get("profile") not in profiles:
            problems.append(f"build target {identifier} 引用未知 profile {target.get('profile')}")
        if "command" not in target or not (target.get("command") is None or isinstance(target.get("command"), str)):
            problems.append(f"build target {identifier} command 必须是字符串或 null")
        if target.get("state") == "existing" and not target.get("command"):
            problems.append(f"build target {identifier} 已启用但缺少 command")
        if target.get("state") == "planned" and target.get("command") is not None:
            problems.append(f"build target {identifier} 尚未启用但声明了 command")
        outputs = target.get("outputs")
        if not isinstance(outputs, list) or not outputs:
            problems.append(f"build target {identifier} 必须声明 outputs")
        else:
            for output in outputs:
                try:
                    _relative_path(root, output, f"build target {identifier} output")
                except CapabilityContractError as error:
                    problems.append(str(error))

    capabilities = payload.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        problems.append("capabilities 必须是非空数组")
        capabilities = []
    _check_unique_ids(capabilities, "capability", problems)

    all_test_ids: list[dict[str, Any]] = []
    all_evidence_ids: list[dict[str, Any]] = []
    for capability in capabilities:
        identifier = capability.get("id", "<missing>")
        for field in ("title", "status", "profile", "modules", "build_targets", "tests", "evidence", "acceptance", "blocks_flash", "depends_on"):
            if field not in capability:
                problems.append(f"{identifier} 缺少字段 {field}")
        if not isinstance(capability.get("title"), str) or not capability.get("title"):
            problems.append(f"{identifier} title 不能为空")
        if capability.get("status") not in STATUSES:
            problems.append(f"{identifier} 状态无效")

        capability_profiles = capability.get("profile")
        if not isinstance(capability_profiles, list) or not capability_profiles:
            problems.append(f"{identifier} profile 必须是非空数组")
        else:
            for profile in capability_profiles:
                if profile not in profiles:
                    problems.append(f"{identifier} 引用未知 profile {profile}")

        capability_targets = capability.get("build_targets")
        if not isinstance(capability_targets, list) or not capability_targets:
            problems.append(f"{identifier} build_targets 必须是非空数组")
        else:
            for target in capability_targets:
                if target not in targets:
                    problems.append(f"{identifier} 引用未知构建 target {target}")

        modules = capability.get("modules")
        if not isinstance(modules, dict):
            problems.append(f"{identifier} modules 必须是对象")
        else:
            for layer in ("firmware", "emulator", "protocol"):
                layer_modules = modules.get(layer)
                if not isinstance(layer_modules, list):
                    problems.append(f"{identifier} modules.{layer} 必须是数组")
                    continue
                for module in layer_modules:
                    try:
                        path, state = _module_state(root, module, f"{identifier} modules.{layer}")
                    except CapabilityContractError as error:
                        problems.append(str(error))
                        continue
                    absolute = _relative_path(root, path, f"{identifier} modules.{layer}")
                    if state == "present" and not absolute.is_file():
                        problems.append(f"{identifier} 模块不存在：{path}")
                    if capability.get("status") in {"implemented", "simulated", "partial"} and state != "present":
                        problems.append(f"{identifier} 已实现能力不能引用未实现模块 {path}")

        tests = capability.get("tests")
        if not isinstance(tests, list) or not tests:
            problems.append(f"{identifier} tests 必须是非空数组")
        else:
            all_test_ids.extend(tests)
            for test in tests:
                if not isinstance(test, dict):
                    problems.append(f"{identifier} 测试引用必须是对象")
                    continue
                if test.get("state") not in {"present", "planned"}:
                    problems.append(f"{identifier} 测试状态无效：{test.get('id')}")
                if test.get("kind") not in {"unit", "integration", "contract"}:
                    problems.append(f"{identifier} 测试类型无效：{test.get('id')}")
                path_value = test.get("path")
                try:
                    absolute = _relative_path(root, path_value, f"{identifier} test")
                except CapabilityContractError as error:
                    problems.append(str(error))
                    continue
                if test.get("state") == "present":
                    if not absolute.is_file():
                        problems.append(f"{identifier} 测试文件不存在：{path_value}")
                    elif test.get("case") and not _case_exists(absolute, test["case"]):
                        problems.append(f"{identifier} 测试用例不存在：{test['case']}")

        evidence = capability.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            problems.append(f"{identifier} evidence 必须是非空数组")
        else:
            all_evidence_ids.extend(evidence)
            for item in evidence:
                if not isinstance(item, dict):
                    problems.append(f"{identifier} 证据引用必须是对象")
                    continue
                if item.get("state") not in {"present", "missing"}:
                    problems.append(f"{identifier} 证据状态无效：{item.get('id')}")
                if item.get("kind") not in {"documentation", "source", "test-source", "test-report", "scope", "hardware-evidence"}:
                    problems.append(f"{identifier} 证据类型无效：{item.get('id')}")
                if not isinstance(item.get("summary"), str) or not item.get("summary"):
                    problems.append(f"{identifier} 证据摘要不能为空：{item.get('id')}")
                if item.get("kind") == "hardware-evidence":
                    requirements = item.get("requirements")
                    if not isinstance(requirements, list) or not requirements:
                        problems.append(f"{identifier} 硬件证据必须列出 requirements")
                if item.get("state") == "present":
                    try:
                        absolute = _relative_path(root, item.get("path"), f"{identifier} evidence")
                    except CapabilityContractError as error:
                        problems.append(str(error))
                        continue
                    if not absolute.is_file():
                        problems.append(f"{identifier} 证据文件不存在：{item.get('path')}")

        if capability.get("status") in {"implemented", "simulated", "partial"}:
            if not isinstance(tests, list) or not any(isinstance(test, dict) and test.get("state") == "present" for test in tests):
                problems.append(f"{identifier} 已实现状态至少需要一项 present 测试")
            if not isinstance(evidence, list) or not any(isinstance(item, dict) and item.get("state") == "present" for item in evidence):
                problems.append(f"{identifier} 已实现状态至少需要一项 present 证据")
        acceptance = capability.get("acceptance")
        if not isinstance(acceptance, list) or not acceptance or not all(isinstance(item, str) and item for item in acceptance):
            problems.append(f"{identifier} acceptance 必须是非空字符串数组")
        if not isinstance(capability.get("blocks_flash"), bool):
            problems.append(f"{identifier} blocks_flash 必须是布尔值")
        if capability.get("status") == "blocked":
            blockers = capability.get("blockers")
            if capability.get("blocks_flash") is not True:
                problems.append(f"{identifier} blocked 能力必须 blocks_flash=true")
            if not isinstance(blockers, list) or not blockers:
                problems.append(f"{identifier} blocked 能力必须列出 blockers")
            else:
                for blocker in blockers:
                    if not isinstance(blocker, dict) or blocker.get("code") not in {"evidence-missing", "not-implemented", "hardware-required", "dependency"}:
                        problems.append(f"{identifier} blocker 无效")
                    elif not isinstance(blocker.get("detail"), str) or not blocker.get("detail"):
                        problems.append(f"{identifier} blocker 缺少 detail")

    _check_unique_ids(all_test_ids, "test", problems)
    _check_unique_ids(all_evidence_ids, "evidence", problems)
    _check_dependencies(capabilities, problems)

    gates = payload.get("release_gates")
    if not isinstance(gates, list):
        problems.append("release_gates 必须是数组")
        gates = []
    if len(gates) != 3 or {gate.get("level") for gate in gates if isinstance(gate, dict)} != {1, 2, 3}:
        problems.append("release_gates 必须且只能包含 L1、L2、L3")
    capability_ids = {item.get("id") for item in capabilities}
    for gate in gates:
        if not isinstance(gate, dict):
            problems.append("release gate 必须是对象")
            continue
        if gate.get("level") in {1, 2}:
            if gate.get("allows_flash") is not False:
                problems.append(f"{gate.get('id')} 不允许刷写")
            if gate.get("produces") != {"hardware_verified": False, "flash_ready": False}:
                problems.append(f"{gate.get('id')} 产物必须明确未实机验证且不可刷写")
        if gate.get("level") == 3:
            if gate.get("allows_flash") is not True:
                problems.append(f"{gate.get('id')} 必须定义受控刷写门")
            if gate.get("produces") != {"hardware_verified": True, "flash_ready": True}:
                problems.append(f"{gate.get('id')} 产物必须表示完成实机验证")
        selectors = int("capability_ids" in gate) + int("capability_selector" in gate)
        if selectors != 1:
            problems.append(f"{gate.get('id')} 必须且只能使用一种能力选择器")
        for selected in gate.get("capability_ids", []):
            if selected not in capability_ids:
                problems.append(f"{gate.get('id')} 引用未知能力 {selected}")

    if problems:
        raise CapabilityContractError("；".join(problems))
    return payload


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="验证 EM10-OpenFW v0.1.0 能力契约")
    parser.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    args = parser.parse_args()
    try:
        payload = validate_contract()
        gates = [evaluate_release_gate(payload, level) for level in (1, 2, 3)]
    except (CapabilityContractError, OSError, ValueError) as error:
        print(f"能力契约无效：{error}")
        return 1
    if args.json:
        print(json.dumps({"passed": True, "capabilities": len(payload["capabilities"]), "gates": gates}, ensure_ascii=False, indent=2))
    else:
        print(f"能力契约有效：{len(payload['capabilities'])} 项能力")
        for gate in gates:
            state = "通过" if gate["passed"] else "阻塞"
            print(f"{gate['gate']}：{state}，目标 flash_ready={gate['produces']['flash_ready']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
