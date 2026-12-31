"""Mutation adequacy for oracles and suites: how many defects that nobody chose does the oracle + suite detect?

Two complementary measurements, both domain-neutral:

1. Source mutation. Apply small syntactic changes (comparison, arithmetic, boolean, integer and short-string constants)
   to a correct reference implementation, one at a time and only on lines the suite actually executes. Run the suite
   against each mutant; it is *killed* if any verdict is Failed (or the mutant crashes). Survivors are reported with
   location and change, because each one is either an equivalent mutant or a blind spot of the suite/oracle.
2. Output-leaf sensitivity. Alter each scalar leaf of a correct produced document, one at a time; a leaf whose change
   still yields Passed is not constrained by any rule. This lists what the oracle does not look at.

Neither replaces human review of the survivors. Scores depend on the operator set and are not comparable across tools.
"""

from __future__ import annotations

import ast
import copy
import json
import sys
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

_COMPARE_SWAP: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
_BINOP_SWAP: dict[type[ast.operator], type[ast.operator]] = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult}


@dataclass(frozen=True)
class Mutant:
    mutant_id: str
    line: int
    operator: str
    before: str
    after: str
    source: str


def _functions(tree: ast.Module, scope: set[str] | None) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Functions to mutate: all, or only top-level functions and classes named in ``scope`` (the system under test,
    not the test harness or twins that happen to share a module)."""
    for top in tree.body:
        if scope is not None and getattr(top, "name", None) not in scope:
            continue
        for fn in ast.walk(top):
            if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                yield fn


def _sites(tree: ast.Module, scope: set[str] | None = None) -> Iterator[tuple[ast.AST, str, int]]:
    """(node, operator, variant) for every mutable site inside function bodies, skipping docstrings and annotations."""
    for fn in _functions(tree, scope):
        body = fn.body[1:] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) and isinstance(fn.body[0].value.value, str) else fn.body
        for stmt in body:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Compare):
                    for i, op in enumerate(node.ops):
                        if type(op) in _COMPARE_SWAP:
                            yield node, f"compare:{i}", 0
                elif isinstance(node, ast.BinOp) and type(node.op) in _BINOP_SWAP:
                    yield node, "binop", 0
                elif isinstance(node, ast.BoolOp):
                    yield node, "boolop", 0
                elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                    yield node, "not", 0
                elif isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
                    yield node, "int", 1
                    yield node, "int", -1
                elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) <= 2 and not isinstance(getattr(node, "parent", None), ast.JoinedStr):
                    yield node, "str", 0


def _apply(node: ast.AST, operator: str, variant: int) -> tuple[str, str]:
    before = ast.unparse(node)
    if operator.startswith("compare:"):
        assert isinstance(node, ast.Compare)
        i = int(operator.split(":")[1])
        node.ops[i] = _COMPARE_SWAP[type(node.ops[i])]()
    elif operator == "binop":
        assert isinstance(node, ast.BinOp)
        node.op = _BINOP_SWAP[type(node.op)]()
    elif operator == "boolop":
        assert isinstance(node, ast.BoolOp)
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif operator == "int":
        assert isinstance(node, ast.Constant) and isinstance(node.value, int)
        node.value = node.value + variant
    elif operator == "str":
        assert isinstance(node, ast.Constant)
        node.value = "" if node.value else " "
    return before, ast.unparse(node)


class _Unwrap(ast.NodeTransformer):
    def __init__(self, target: ast.AST) -> None:
        self.target = target

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        return node.operand if node is self.target else node


def _mark_parents(tree: ast.AST) -> None:
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent  # type: ignore[attr-defined]


def mutants(source: str, covered_lines: set[int] | None = None, prefix: str = "MUT", scope: set[str] | None = None) -> list[Mutant]:
    """Every single-site mutant of ``source`` on covered lines (all lines when ``covered_lines`` is None)."""
    probe = ast.parse(source)
    _mark_parents(probe)
    total = sum(1 for _ in _sites(probe, scope))
    out: list[Mutant] = []
    for k in range(total):
        tree = ast.parse(source)
        _mark_parents(tree)
        node, operator, variant = next(s for i, s in enumerate(_sites(tree, scope)) if i == k)
        line = getattr(node, "lineno", 0)
        if covered_lines is not None and line not in covered_lines:
            continue
        if operator == "not":
            before = ast.unparse(node)
            tree = _Unwrap(node).visit(tree)
            after = ast.unparse(node.operand)  # type: ignore[attr-defined]
        else:
            before, after = _apply(node, operator, variant)
        if before == after:
            continue
        ast.fix_missing_locations(tree)
        out.append(Mutant(f"{prefix}-{len(out) + 1:03d}", line, operator.split(":")[0], before[:80], after[:80], ast.unparse(tree)))
    return out


def load_mutant(m: Mutant, module_name: str, filename: str) -> types.ModuleType:
    module = types.ModuleType(module_name)
    module.__file__ = filename
    code = compile(m.source, filename, "exec")
    sys.modules[module_name] = module  # dataclasses resolve annotations through sys.modules while the class is built
    try:
        exec(code, module.__dict__)  # noqa: S102 - our own reference implementation, mutated
    finally:
        sys.modules.pop(module_name, None)
    return module


def covered_lines(filename: str, run: Callable[[], Any]) -> set[int]:
    """Lines of ``filename`` executed by ``run``. Uses sys.monitoring so it coexists with coverage tools."""
    mon = sys.monitoring
    tool = next(i for i in range(6) if mon.get_tool(i) is None)
    lines: set[int] = set()

    def on_line(code: types.CodeType, line: int) -> Any:
        if code.co_filename != filename:
            return mon.DISABLE
        lines.add(line)
        return None

    mon.use_tool_id(tool, "verigate-coverage")
    try:
        mon.register_callback(tool, mon.events.LINE, on_line)
        mon.set_events(tool, mon.events.LINE)
        run()
    finally:
        mon.set_events(tool, 0)
        mon.register_callback(tool, mon.events.LINE, None)
        mon.free_tool_id(tool)
    return lines


SuiteRunner = Callable[[types.ModuleType], list[str]]


def run_mutation(source: str, filename: str, module_name: str, suite: SuiteRunner, baseline: types.ModuleType, prefix: str = "MUT", scope: set[str] | None = None) -> dict[str, Any]:
    """Kills each covered mutant with ``suite`` (which returns one qualification per case for a given module)."""
    base_quals = suite(baseline)
    if any(q != "Passed" for q in base_quals):
        raise ValueError("the suite must pass on the unmutated implementation before mutants are meaningful")
    lines = covered_lines(baseline.__file__ or filename, lambda: suite(baseline))
    results = []
    for m in mutants(source, lines, prefix, scope):
        try:
            quals = suite(load_mutant(m, module_name, filename))
            status = "killed" if "Failed" in quals else "incomplete" if any(q != "Passed" for q in quals) else "survived"
            killing = sum(q == "Failed" for q in quals)
        except Exception as exc:
            status, killing = f"crashed:{type(exc).__name__}", 0
        results.append({"mutant_id": m.mutant_id, "line": m.line, "operator": m.operator, "before": m.before, "after": m.after, "status": status, "killing_cases": killing})
    killed = sum(r["status"] == "killed" for r in results)
    crashed = sum(r["status"].startswith("crashed") for r in results)
    survived = [r for r in results if r["status"] == "survived"]
    return {
        "cases": len(base_quals),
        "covered_lines": len(lines),
        "mutants": len(results),
        "killed_by_oracle": killed,
        "crashed": crashed,
        "incomplete": sum(r["status"] == "incomplete" for r in results),
        "survived": len(survived),
        "oracle_kill_rate": round(killed / (len(results) - crashed), 3) if len(results) > crashed else None,
        "survivors": survived,
        "results": results,
    }


# ---------------------------------------------------------------------- output-leaf sensitivity


def _json_leaf_variants(doc: Any) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []

    def visit(v: Any, path: list[Any]) -> None:
        if isinstance(v, dict):
            for k, x in v.items():
                visit(x, [*path, k])
        elif isinstance(v, list):
            for i, x in enumerate(v):
                visit(x, [*path, i])
        else:
            mutated = copy.deepcopy(doc)
            cur = mutated
            for p in path[:-1]:
                cur = cur[p]
            cur[path[-1]] = v + 1 if isinstance(v, int) and not isinstance(v, bool) else f"{v}X" if isinstance(v, str) else v
            label = ".".join(str(p) if not isinstance(p, int) else "[]" for p in path).replace(".[]", "[]")
            out.append((label, mutated))

    visit(doc, [])
    return out


def _xml_leaf_variants(xml: str) -> list[tuple[str, str]]:
    from lxml import etree

    from verigate.adapters.xml import parse_secure

    root = parse_secure(xml.encode())
    out = []
    leaves = [el for el in root.iter() if isinstance(el.tag, str) and len(el) == 0 and el.text]
    for idx in range(len(leaves)):
        copy_root = parse_secure(xml.encode())
        target = [el for el in copy_root.iter() if isinstance(el.tag, str) and len(el) == 0 and el.text][idx]
        target.text = target.text + "X" if not target.text.isdigit() else str(int(target.text) + 1)
        path = "/".join(etree.QName(a).localname for a in reversed(list(target.iterancestors()))) + "/" + etree.QName(target).localname
        out.append((path, etree.tostring(copy_root, xml_declaration=True, encoding="UTF-8").decode()))
    return out


def leaf_sensitivity(oracle: Any, case: dict[str, Any], observation: dict[str, Any], output_key: str, fmt: str, ignore: set[str] | None = None, outcomes_key: str = "outcomes") -> dict[str, Any]:
    """For one accepted single-step case: which produced leaves can change without any rule noticing?

    ``outcomes_key`` and ``output_key`` are the pack's observation keys (``pack.observation``)."""
    raw = observation[outcomes_key][0][output_key]
    variants: list[tuple[str, Any]] = _xml_leaf_variants(raw) if fmt == "xml" else [(p, json.dumps(d, ensure_ascii=False)) for p, d in _json_leaf_variants(json.loads(raw))]
    unconstrained, constrained = [], []
    for path, mutated in variants:
        if ignore and path in ignore:
            continue
        obs = copy.deepcopy(observation)
        obs[outcomes_key][0][output_key] = mutated
        q = oracle.evaluate(case, obs)["qualification"]
        (constrained if q == "Failed" else unconstrained).append(path)
    return {"leaves": len(constrained) + len(unconstrained), "constrained": len(constrained), "unconstrained": sorted(set(unconstrained))}
