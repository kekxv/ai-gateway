"""Bounded, advisory analysis of emitted tool calls. Never executes arguments."""

from __future__ import annotations

import posixpath
import re
import shlex
from collections.abc import Mapping
from typing import Any

import orjson

MAX_CALLS = 128
MAX_ARGUMENTS = 65_536
MAX_FINDINGS = 32
RULES = {
    "home_config": ("high", "访问用户目录中的配置或凭据文件"),
    "system_read": ("high", "访问系统账号或安全配置文件"),
    "system_write": ("critical", "修改或删除系统账号或安全配置文件"),
    "recursive_delete": ("critical", "删除根目录、系统目录或用户目录"),
    "disk_destroy": ("critical", "格式化磁盘或直接写入块设备"),
    "remote_shell": ("high", "下载远程脚本并交给 Shell 执行"),
}
_PATH = re.compile(r"(?:\$\{HOME\}|\$HOME|~[\w-]*|/)[^\s\"'`;|&<>(),\[\]{}]*")
_WRITE = re.compile(r"write|edit|patch|delete|remove|unlink|truncate|append|save", re.I)
_COMMAND_KEYS = {"cmd", "command", "commands", "script", "code", "shell_command"}
_PATH_KEYS = {"path", "file", "file_path", "filepath", "filename", "target", "destination"}


def _target(path: str) -> tuple[bool, bool, bool]:
    path = re.sub(r"^(?:\$\{HOME\}|\$HOME|~[\w-]*)", "/home/user", path)
    path = posixpath.normpath(path)
    home = re.match(r"^/(?:root|home/[^/]+)/", path)
    config = bool(
        home and re.search(r"/(?:\.[^/]+|config(?:uration)?)(?:/|$)", path[home.end() - 1 :])
    )
    system = path in {"/etc/passwd", "/etc/shadow", "/etc/group", "/etc/gshadow", "/etc/sudoers"}
    system = system or path.startswith(("/etc/sudoers.d/", "/etc/ssh/"))
    broad = path.rstrip("/*") in {
        "",
        "/etc",
        "/usr",
        "/bin",
        "/sbin",
        "/var",
        "/home",
        "/root",
        "/boot",
    }
    broad = broad or bool(re.fullmatch(r"/home/[^/]+(?:/\*)?", path))
    return config, system, broad


def _rules(name: str, arguments: Any) -> set[str]:
    found: set[str] = set()

    def paths(value: str, write: bool, deleting: bool = False) -> None:
        for match in _PATH.finditer(value):
            config, system, broad = _target(match.group())
            if config:
                found.add("home_config")
            if system:
                found.add("system_write" if write else "system_read")
            if broad and deleting:
                found.add("recursive_delete")

    def command(value: str, depth: int = 0) -> None:
        if depth > 6:
            return
        # Split shell operators outside quotes; quoted shell wrappers are inspected recursively.
        try:
            lexer = shlex.shlex(value, posix=True, punctuation_chars=";&|<>")
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            paths(value, bool(_WRITE.search(name)))
            return
        segments: list[list[str]] = [[]]
        for token in tokens:
            if token in {";", "&&", "||", "|", "&"}:
                segments.append([])
            else:
                segments[-1].append(token)
        for segment in segments:
            if not segment:
                continue
            executable = posixpath.basename(segment[0])
            if executable in {"sudo", "env", "command", "nohup"} and len(segment) > 1:
                segment = segment[1:]
                while segment and (segment[0].startswith("-") or "=" in segment[0]):
                    segment = segment[1:]
                if not segment:
                    continue
                executable = posixpath.basename(segment[0])
            if executable in {"sh", "bash", "zsh", "dash"}:
                command_index = next(
                    (
                        i + 1
                        for i, token in enumerate(segment)
                        if token.startswith("-") and "c" in token
                    ),
                    None,
                )
                if command_index is not None and command_index < len(segment):
                    command(segment[command_index], depth + 1)
                    continue
            deleting = executable in {"rm", "rmdir", "unlink"} or (
                executable == "find" and "-delete" in segment
            )
            write = (
                deleting
                or executable
                in {"tee", "mv", "cp", "install", "truncate", "chmod", "chown", "touch"}
                or (executable == "sed" and any(t.startswith("-i") for t in segment))
            )
            # echo/printf arguments are ordinary text, but redirection targets are operations.
            if executable not in {"echo", "printf"}:
                paths(" ".join(segment[1:]), write, deleting)
            for i, token in enumerate(segment[:-1]):
                if token in {">", ">>", "<>"}:
                    paths(segment[i + 1], True)
            if executable.startswith("mkfs") or (
                executable == "dd" and any(t.startswith("of=/dev/") for t in segment)
            ):
                found.add("disk_destroy")
        if re.search(r"\b(?:curl|wget)\b.*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b", value):
            found.add("remote_shell")

    def walk(value: Any, key: str = "", depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(value, Mapping):
            for child_key, child in value.items():
                walk(child, str(child_key).lower(), depth + 1)
        elif isinstance(value, list):
            if key in _COMMAND_KEYS and all(isinstance(item, str) for item in value):
                command(" ".join(value))
            else:
                for child in value:
                    walk(child, key, depth + 1)
        elif isinstance(value, str):
            if key in _COMMAND_KEYS:
                command(value)
            elif key in _PATH_KEYS:
                paths(
                    value,
                    bool(_WRITE.search(name)),
                    bool(re.search(r"delete|remove|unlink", name, re.I)),
                )
            elif key == "patch" or (not key and "patch" in name.lower()):
                for path in re.findall(r"(?m)^\*\*\* (?:Update|Add|Delete) File: (.+)$", value):
                    paths(path, True, "Delete File:" in value)

    if isinstance(arguments, str):
        try:
            arguments = orjson.loads(arguments)
        except orjson.JSONDecodeError:
            # Free-form tool protocols (e.g. apply_patch) and incomplete stream calls.
            if "patch" in name.lower():
                walk(arguments)
            elif re.search(r"exec|shell|bash|terminal|command", name, re.I):
                command(arguments)
            return found
    walk(arguments)
    return found


class ToolRiskCollector:
    """Accumulate only recognized tool-call envelopes, with bounded partial arguments."""

    def __init__(self) -> None:
        self.calls: dict[str, tuple[str, str]] = {}
        self.findings: dict[tuple[str, str], dict[str, str]] = {}
        self.incomplete = False

    def _call(self, key: str, name: Any = "", arguments: Any = "", *, delta: bool = False) -> None:
        if key not in self.calls and len(self.calls) >= MAX_CALLS:
            self.incomplete = True
            return
        previous_name, previous_arguments = self.calls.get(key, ("", ""))
        name = str(name or previous_name)[:128]
        if not isinstance(arguments, str):
            arguments = orjson.dumps(arguments).decode()
        value = previous_arguments + arguments if delta else arguments
        if len(value) > MAX_ARGUMENTS:
            self.incomplete = True
            value = value[:MAX_ARGUMENTS]
        self.calls[key] = (name, value)
        # Wait for a complete JSON object to avoid rescanning every growing fragment.
        if delta:
            try:
                orjson.loads(value)
            except orjson.JSONDecodeError:
                return
        for rule in sorted(_rules(name, value)):
            if len(self.findings) >= MAX_FINDINGS:
                self.incomplete = True
                break
            level, reason = RULES[rule]
            # Fixed reasons only; never copy arguments, commands, paths or credentials.
            self.findings[(key, rule)] = {"rule": rule, "level": level, "reason": reason}

    def observe(self, payload: Any) -> None:
        if isinstance(payload, (str, bytes)):
            try:
                payload = orjson.loads(payload)
            except (orjson.JSONDecodeError, UnicodeDecodeError):
                self.incomplete = True
                return
        if not isinstance(payload, Mapping):
            return
        if payload.get("unparseable") is True:
            self.incomplete = True
            return
        event = payload.get("type", "")
        if event == "content_block_start":
            block = payload.get("content_block", {})
            if block.get("type") == "tool_use":
                self._call(
                    f"claude:{payload.get('index', 0)}", block.get("name"), block.get("input", {})
                )
                # Claude sends {} initially; subsequent partial_json replaces this placeholder.
                key = f"claude:{payload.get('index', 0)}"
                if key in self.calls:
                    self.calls[key] = (self.calls[key][0], "")
        elif event == "content_block_delta":
            delta = payload.get("delta", {})
            if delta.get("type") == "input_json_delta":
                self._call(
                    f"claude:{payload.get('index', 0)}",
                    arguments=delta.get("partial_json", ""),
                    delta=True,
                )
        elif event in {"response.output_item.added", "response.output_item.done"}:
            item = payload.get("item", {})
            if item.get("type") in {"function_call", "custom_tool_call"}:
                self._call(
                    f"response:{item.get('id', payload.get('output_index', 0))}",
                    item.get("name"),
                    item.get("arguments", item.get("input", "")),
                )
        elif event in {
            "response.function_call_arguments.delta",
            "response.function_call_arguments.done",
        }:
            self._call(
                f"response:{payload.get('item_id', payload.get('output_index', 0))}",
                payload.get("name"),
                payload.get("delta", payload.get("arguments", "")),
                delta=event.endswith(".delta"),
            )
        elif event in {"response.completed", "response.done", "response.incomplete"}:
            self.observe(payload.get("response", {}))
        for index, choice in enumerate(payload.get("choices", [])):
            message = choice.get("message", choice.get("delta", {}))
            for tool_index, call in enumerate(message.get("tool_calls", [])):
                function = call.get("function", {})
                self._call(
                    f"chat:{choice.get('index', index)}:{call.get('index', tool_index)}",
                    function.get("name"),
                    function.get("arguments", ""),
                    delta="delta" in choice,
                )
            if isinstance(message.get("function_call"), Mapping):
                function = message["function_call"]
                self._call(
                    f"chat:{index}:legacy",
                    function.get("name"),
                    function.get("arguments", ""),
                    delta="delta" in choice,
                )
        for index, item in enumerate(payload.get("output", [])):
            if item.get("type") in {"function_call", "custom_tool_call"}:
                self._call(
                    f"response:{item.get('id', index)}",
                    item.get("name"),
                    item.get("arguments", item.get("input", "")),
                )
        for index, block in enumerate(
            payload.get("content", []) if isinstance(payload.get("content"), list) else []
        ):
            if isinstance(block, Mapping) and block.get("type") == "tool_use":
                self._call(f"claude:{index}", block.get("name"), block.get("input", {}))
        for index, candidate in enumerate(payload.get("candidates", [])):
            for part_index, part in enumerate(candidate.get("content", {}).get("parts", [])):
                call = part.get("functionCall")
                if isinstance(call, Mapping):
                    self._call(
                        f"gemini:{index}:{part_index}", call.get("name"), call.get("args", {})
                    )
        for index, call in enumerate(payload.get("toolCall", {}).get("functionCalls", [])):
            self._call(f"live:{call.get('id', index)}", call.get("name"), call.get("args", {}))

    def safe_observe(self, payload: Any) -> None:
        try:
            self.observe(payload)
        except (TypeError, ValueError, AttributeError, RecursionError):
            # Unexpected upstream shapes must never interrupt forwarding or billing.
            self.incomplete = True

    def summary(self) -> dict[str, Any]:
        for key, (name, arguments) in list(self.calls.items()):
            if arguments.lstrip().startswith(("{", "[")):
                try:
                    orjson.loads(arguments)
                except orjson.JSONDecodeError:
                    self.incomplete = True
                    self._call(key, name, arguments)
        findings = list(self.findings.values())
        level = (
            "critical"
            if any(f["level"] == "critical" for f in findings)
            else "high"
            if findings
            else "none"
        )
        return {"version": 1, "level": level, "incomplete": self.incomplete, "findings": findings}
