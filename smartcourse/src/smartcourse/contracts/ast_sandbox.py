"""AST whitelist sandbox compiler for ExecutableStateModule kernels."""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

MAX_LOOP_BOUND = 256
MAX_AST_NODES = 1200

ALLOWED_IMPORTS = {"math", "numpy"}
ALLOWED_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "len": len,
    "list": list,
    "dict": dict,
    "max": max,
    "min": min,
    "pow": pow,
    "range": range,
    "round": round,
    "sorted": sorted,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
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
    "input",
    "breakpoint",
    "help",
    "dir",
    "type",
    "object",
}

FORBIDDEN_ATTR_ROOTS = {
    "os",
    "sys",
    "subprocess",
    "pathlib",
    "socket",
    "http",
    "urllib",
    "shutil",
    "pickle",
    "ctypes",
    "importlib",
}

ALLOWED_MATH_ATTRS = {
    "sqrt",
    "exp",
    "log",
    "log10",
    "log2",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "atan2",
    "floor",
    "ceil",
    "fabs",
    "isfinite",
    "isnan",
    "isinf",
    "pi",
    "e",
    "hypot",
    "tanh",
}

ALLOWED_NP_ATTRS = {
    "array",
    "asarray",
    "dot",
    "matmul",
    "linalg",
    "zeros",
    "ones",
    "linspace",
    "arange",
    "clip",
    "round",
    "abs",
    "sum",
    "mean",
    "std",
    "sqrt",
    "exp",
    "log",
    "sin",
    "cos",
    "tan",
    "tanh",
    "maximum",
    "minimum",
    "argmax",
    "argmin",
    "isfinite",
    "float64",
    "int64",
    "pi",
    "e",
}

ALLOWED_AST_NODES = (
    ast.Module,
    ast.Import,
    ast.ImportFrom,
    ast.alias,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.Expr,
    ast.If,
    ast.IfExp,
    ast.For,
    ast.Compare,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Attribute,
    ast.Subscript,
    ast.Slice,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Set,
    ast.ListComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.keyword,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.MatMult,
    ast.USub,
    ast.UAdd,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Is,
    ast.IsNot,
    ast.Pass,
    ast.Continue,
    ast.Break,
)


class ASTSecurityError(ValueError):
    """Raised when kernel source violates the static AST whitelist."""


class _SafeMathProxy:
    def __init__(self) -> None:
        for name in ALLOWED_MATH_ATTRS:
            setattr(self, name, getattr(math, name))


class _SafeLinalgProxy:
    norm = staticmethod(np.linalg.norm)
    det = staticmethod(np.linalg.det)
    inv = staticmethod(np.linalg.inv)


class _SafeNumpyProxy:
    linalg = _SafeLinalgProxy()

    def __init__(self) -> None:
        for name in ALLOWED_NP_ATTRS:
            if name == "linalg":
                continue
            setattr(self, name, getattr(np, name))


_SAFE_MATH = _SafeMathProxy()
_SAFE_NP = _SafeNumpyProxy()


def _safe_range(*args: Any) -> range:
    r = range(*args)
    if len(r) > MAX_LOOP_BOUND:
        raise ASTSecurityError(f"range length {len(r)} exceeds MAX_LOOP_BOUND={MAX_LOOP_BOUND}")
    return r


def _validate_for_bound(node: ast.For) -> None:
    if isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range":
        if all(isinstance(a, ast.Constant) and isinstance(a.value, int) for a in node.iter.args):
            vals = [a.value for a in node.iter.args]
            est = len(range(*vals))
            if est > MAX_LOOP_BOUND:
                raise ASTSecurityError(f"Static loop bound {est} exceeds MAX_LOOP_BOUND={MAX_LOOP_BOUND}")
        return
    if isinstance(node.iter, (ast.List, ast.Tuple, ast.Set, ast.Name, ast.Subscript, ast.Call)):
        return
    raise ASTSecurityError("Unsupported for-loop iterable in AST sandbox")


def validate_kernel_ast(source: str) -> ast.Module:
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise ASTSecurityError(f"Kernel syntax error: {exc}") from exc

    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise ASTSecurityError(f"Kernel AST exceeds node limit {MAX_AST_NODES}")

    for node in nodes:
        if not isinstance(node, ALLOWED_AST_NODES):
            raise ASTSecurityError(f"Disallowed AST construct: {type(node).__name__}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    raise ASTSecurityError(f"Disallowed import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORTS:
                raise ASTSecurityError(f"Disallowed import-from: {node.module}")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise ASTSecurityError(f"Disallowed dunder identifier: {node.id}")
            if node.id in FORBIDDEN_ATTR_ROOTS or node.id in FORBIDDEN_CALL_NAMES:
                raise ASTSecurityError(f"Disallowed identifier: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise ASTSecurityError(f"Disallowed private/dunder attribute: {node.attr}")
            if isinstance(node.value, ast.Name) and node.value.id in FORBIDDEN_ATTR_ROOTS:
                raise ASTSecurityError(f"Disallowed module access: {node.value.id}.{node.attr}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES:
                raise ASTSecurityError(f"Disallowed call: {node.func.id}")
        elif isinstance(node, ast.For):
            _validate_for_bound(node)
        elif isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                raise ASTSecurityError("Decorators are disallowed in kernel functions")
            if node.name.startswith("_"):
                raise ASTSecurityError(f"Disallowed private function name: {node.name}")

    return tree


def _extract_function_dependencies(tree: ast.Module) -> tuple[list[str], dict[str, list[str]], list[str]]:
    top_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    func_names = [f.name for f in top_funcs]
    func_set = set(func_names)
    deps: dict[str, list[str]] = {}
    for f in top_funcs:
        called: set[str] = set()
        for sub in ast.walk(f):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in func_set:
                if sub.func.id != f.name:
                    called.add(sub.func.id)
            # Detect dataflow dependencies via state["upstream"] or state.get("upstream")
            if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id == "state":
                if isinstance(sub.slice, ast.Constant) and isinstance(sub.slice.value, str):
                    target_fn = f"node_{sub.slice.value}"
                    if target_fn in func_set and target_fn != f.name:
                        called.add(target_fn)
            elif (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and isinstance(sub.func.value, ast.Name)
                and sub.func.value.id == "state"
                and sub.func.attr == "get"
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
            ):
                target_fn = f"node_{sub.args[0].value}"
                if target_fn in func_set and target_fn != f.name:
                    called.add(target_fn)
        deps[f.name] = sorted(called)

    # Kahn topological sort
    indeg = {name: 0 for name in func_names}
    rev: dict[str, list[str]] = {name: [] for name in func_names}
    for fn, cal in deps.items():
        indeg[fn] = len(cal)
        for c in cal:
            rev[c].append(fn)
    queue = [n for n in func_names if indeg[n] == 0]
    order: list[str] = []
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in rev[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(func_names):
        raise ASTSecurityError("Recursive or cyclic dependency detected among kernel functions")
    return func_names, deps, order


def _safe_import(name: str, globals_: Any = None, locals_: Any = None, fromlist: Any = (), level: int = 0) -> Any:
    root = name.split(".")[0]
    if root == "math":
        return _SAFE_MATH
    if root == "numpy":
        return _SAFE_NP
    raise ASTSecurityError(f"Runtime import blocked: {name}")


@dataclass
class CompiledKernel:
    source: str
    namespace: dict[str, Any]
    node_functions: dict[str, Callable[..., Any]]
    predicate_functions: dict[str, Callable[..., Any]]
    entry_function: Callable[..., Any] | None
    function_deps: dict[str, list[str]] = field(default_factory=dict)
    topo_order: list[str] = field(default_factory=list)
    param_deps: dict[str, set[str]] = field(default_factory=dict)


def _infer_param_deps(tree: ast.Module) -> dict[str, set[str]]:
    """Infer which theta['key'] keys each top-level function directly reads."""
    out: dict[str, set[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        keys: set[str] = set()
        for sub in ast.walk(node):
            # Matches theta["key"] or theta.get("key", ...)
            if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id == "theta":
                if isinstance(sub.slice, ast.Constant) and isinstance(sub.slice.value, str):
                    keys.add(sub.slice.value)
            elif (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and isinstance(sub.func.value, ast.Name)
                and sub.func.value.id == "theta"
                and sub.func.attr == "get"
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
            ):
                keys.add(sub.args[0].value)
        out[node.name] = keys
    return out


def compile_kernel_module(source: str) -> CompiledKernel:
    tree = validate_kernel_ast(source)
    func_names, deps, topo_order = _extract_function_dependencies(tree)
    param_deps = _infer_param_deps(tree)

    safe_builtins = dict(ALLOWED_BUILTINS)
    safe_builtins["range"] = _safe_range
    safe_builtins["__import__"] = _safe_import

    namespace: dict[str, Any] = {
        "__builtins__": safe_builtins,
        "math": _SAFE_MATH,
        "np": _SAFE_NP,
        "numpy": _SAFE_NP,
    }
    code_obj = compile(tree, filename="<smartcourse_kernel>", mode="exec")
    exec(code_obj, namespace)  # noqa: S102 — AST strictly validated against whitelist

    node_funcs: dict[str, Callable[..., Any]] = {}
    pred_funcs: dict[str, Callable[..., Any]] = {}
    entry_fn: Callable[..., Any] | None = None

    for name in func_names:
        fn = namespace.get(name)
        if not callable(fn):
            continue
        if name.startswith("pred_"):
            pred_funcs[name[len("pred_"):]] = fn
        elif name == "compute":
            entry_fn = fn
        elif name.startswith("node_"):
            node_funcs[name[len("node_"):]] = fn

    return CompiledKernel(
        source=source,
        namespace=namespace,
        node_functions=node_funcs,
        predicate_functions=pred_funcs,
        entry_function=entry_fn,
        function_deps=deps,
        topo_order=topo_order,
        param_deps=param_deps,
    )
