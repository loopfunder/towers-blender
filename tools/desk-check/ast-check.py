#!/usr/bin/env python3
"""
Static Python AST lint for towers-blender contributor build.py scripts.
Runs purely on syntax trees (zero execution).

NOTE: This is a lint that catches honest mistakes, NOT a security boundary.
Untrusted contributor code isolation is the container's job.

Allowed imports ONLY: bpy, bmesh, mathutils, math
Blocks forbidden builtins, dunder escapes, bpy aliasing/from-imports,
and Blender file/script I/O operators.
"""

import ast
import json
import sys
from pathlib import Path

ALLOWED_IMPORTS = {
    "bpy",
    "bmesh",
    "mathutils",
    "math",
}

FORBIDDEN_CALL_NAMES = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "breakpoint",
    "input",
    "memoryview",
    "help",
}

FORBIDDEN_BPY_PREFIXES = (
    "bpy.ops.wm.",
    "bpy.ops.export_scene.",
    "bpy.ops.import_scene.",
    "bpy.ops.script.",
    "bpy.ops.file.",
    "bpy.data.images.load",
    "bpy.data.libraries.",
    "bpy.path.",
    "bpy.utils.execfile",
)

SAFE_DUNDERS = {"__name__"}


def dotted_attr(node: ast.AST) -> str:
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def check_source(source: str, filename: str = "build.py") -> dict:
    errors = []
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {"ok": False, "errors": [f"SyntaxError at line {exc.lineno}: {exc.msg}"]}

    has_build_fn = any(
        isinstance(stmt, ast.FunctionDef) and stmt.name == "build"
        for stmt in tree.body
    )

    for node in ast.walk(tree):
        # 1. Import allowlist
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS:
                    errors.append(f"Line {node.lineno}: forbidden import '{alias.name}'")
                elif alias.name == "bpy" and alias.asname is not None:
                    errors.append(
                        f"Line {node.lineno}: aliasing 'bpy' as '{alias.asname}' is forbidden"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                errors.append(f"Line {node.lineno}: relative imports are forbidden")
            mod = node.module or ""
            if mod == "bpy":
                errors.append(
                    f"Line {node.lineno}: 'from bpy import ...' is forbidden; use 'import bpy'"
                )
            elif mod not in ALLOWED_IMPORTS:
                errors.append(f"Line {node.lineno}: forbidden from-import '{mod}'")

        # 2. Forbidden direct builtin names & dunder identifier escapes
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_CALL_NAMES:
                errors.append(f"Line {node.lineno}: forbidden builtin/identifier '{node.id}'")
            elif node.id.startswith("__") and node.id.endswith("__") and node.id not in SAFE_DUNDERS:
                errors.append(f"Line {node.lineno}: forbidden dunder identifier '{node.id}'")

        # 3. Forbidden dunder attribute escapes & bpy file/script I/O
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                errors.append(f"Line {node.lineno}: forbidden dunder attribute '.{node.attr}'")
            full = dotted_attr(node)
            for bad in FORBIDDEN_BPY_PREFIXES:
                if full == bad.rstrip(".") or full.startswith(bad):
                    errors.append(f"Line {node.lineno}: forbidden Blender I/O attribute '{full}'")

        # 4. Forbidden 3-arg type() dynamic class creation
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "type" and len(node.args) > 1:
                errors.append(f"Line {node.lineno}: dynamic 3-argument type() is forbidden")

    if not has_build_fn:
        errors.append("Missing required top-level function `def build():`")

    return {"ok": len(errors) == 0, "errors": errors}


def main():
    if len(sys.argv) != 2:
        print(json.dumps({"ok": False, "errors": ["Usage: ast-check.py <path/to/build.py>"]}))
        sys.exit(2)
    path = Path(sys.argv[1])
    if not path.is_file():
        print(json.dumps({"ok": False, "errors": [f"File not found: {path}"]}))
        sys.exit(1)
    result = check_source(path.read_text(encoding="utf-8"), filename=path.name)
    print(json.dumps(result))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
