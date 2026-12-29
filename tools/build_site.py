"""Build the public explainer (GitHub Pages): one self-contained HTML file per language.

`site/page.en.html` and `site/page.ja.html` hold the text, `site/style.css` and `site/app.js` the shared look and
behaviour. Numbers and simulator results are never typed by hand: `--data` computes them from the code of this
repository and from the evidence JSON into `site/data.json`, and the pages read them from there.

Usage:
    uv run python tools/build_site.py --data    # regenerate site/data.json
    uv run python tools/build_site.py           # check everything, then write build/site/
    uv run python tools/build_site.py --check   # check only

Page syntax:
    href="repo:docs/prd.md#anchor"   a file of this repository; the target and the anchor must exist. The Japanese page
                                     links to the `.ja.md` sibling when there is one
    {{kpi.oracle.detected}}          a value from site/data.json
    {{asset:docs/images/x.png}}      a data URI
    {{threats}}, {{adrs}}            tables rendered from the threat model and the ADR index in the page's language
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from itertools import zip_longest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_docs  # noqa: E402

REPOSITORY = "https://github.com/ks6088ts-labs/verification-factory"
PAGES = {"en": "index.html", "ja": "ja/index.html"}
AZURE = "docs/evidence/azure"
LOCAL = "docs/evidence/local"
SURGE = [round(1 + step / 10, 1) for step in range(11)]
REMITTANCE_LINE = 35
MIME = {".png": "image/png", ".svg": "image/svg+xml"}


def read_json(root: Path, name: str) -> Any:
    return json.loads((root / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- data


def drills(root: Path) -> dict[str, Any]:
    from factory.twin.resilience import MANDATORY_DRILLS, DrillCriteria, run_drill

    result: dict[str, Any] = {"limit_s": DrillCriteria().max_resume_s, "banks": {}}
    for bank in ("bank-a", "bank-b"):
        profile = read_json(root, f"banks/{bank}/profile.json")
        runs = {}
        for scenario, intensity in [*((name, 1.0) for name in MANDATORY_DRILLS), *(("surge_during_fallback", x) for x in SURGE)]:
            r = run_drill(
                scenario,
                failover_s=profile["failover_seconds"],
                secondary_capacity_tps=profile["secondary_capacity_tps"],
                fallback_capacity_tps=profile["fallback_capacity_tps"],
                intensity=intensity,
            )
            cleared = r.backlog_cleared_at_s
            points = [[p["t"], p["backlog"]] for p in r.timeline]
            if cleared is not None:
                points.append([cleared, 0])
            runs[f"{scenario}@{intensity}"] = {
                "passed": r.passed,
                "resume": r.recovery_seconds,
                "clear": None if cleared is None else round(cleared - r.input_end_at_s, 1),
                "peak": r.peak_backlog,
                "offered": r.offered,
                "fault": r.fault_at_s,
                "resumed": r.resume_at_s,
                "input_end": r.input_end_at_s,
                "points": points,
            }
        result["banks"][bank] = {"fallback_tps": profile["fallback_capacity_tps"], "runs": runs}
    return result


def truncation(root: Path) -> dict[str, Any]:
    """Characters that survive the conversion, for every length of the payment note that Bank-B's profile allows."""
    from lxml import etree

    from factory.iso.legacy import LegacyTransfer
    from factory.sut.gateway import Gateway

    with (root / "kit/cases/templates.jsonl").open(encoding="utf-8") as lines:
        template = json.loads(next(lines))["input"]
    bic = {"debtor": "BKBBJPJTXXX", "creditor": "BKAAJPJTXXX"}
    transfer = {**template, **{party: {**template[party], "bic": code} for party, code in bic.items()}}
    width, count = REMITTANCE_LINE, read_json(root, "banks/bank-b/profile.json")["remittance_max_lines"]
    kept: dict[str, list[int]] = {}
    for build in ("gw-b-1.3", "gw-b-1.4"):
        kept[build] = []
        for length in range(1, width * count + count):
            source = LegacyTransfer.model_validate({**transfer, "remittance": ["x" * length]})
            document = etree.fromstring(Gateway(build).convert(source).encode())
            parts = [e.text or "" for name in ("Ustrd", "AddtlRmtInf") for e in document.iter("{*}" + name)]
            kept[build].append(len("".join(parts)))
    return {"kept": kept, "max": width * count + count - 1}


def readiness() -> dict[str, Any]:
    """Every combination of evidence, judged with and without the requirement that the run itself has finished."""
    from datetime import UTC, datetime, timedelta

    from verigate.governance import Evidence, Requirement, assess

    now = datetime(2026, 1, 1, tzinfo=UTC)
    names = ("tests", "run", "drill", "review")
    outcomes = {"p": "passed", "f": "failed", "u": "undetermined"}
    table = {}
    for version in ("first", "fixed"):
        required = [Requirement(n, max_age=timedelta(hours=48)) for n in names if version == "fixed" or n != "run"]
        for tests in "pfu":
            for run in "pu":
                for drill in "pfm":
                    for review in "pfm":
                        for fresh in "ys":
                            issued = now - timedelta(hours=1 if fresh == "y" else 49)
                            states = dict(zip(names, (tests, run, drill, review), strict=True))
                            evidence = [Evidence(n, outcomes[s], issued) for n, s in states.items() if s != "m"]
                            verdict = assess(required, evidence, now)
                            table[f"{version}:{tests}{run}{drill}{review}{fresh}"] = [verdict.status, list(verdict.reasons)]
    return table


def monitoring(root: Path) -> list[dict[str, Any]]:
    from factory.monitor.engine import options_for

    rules = read_json(root, "kit/rules/monitor-rules.json")["rules"]
    return [
        {
            "rule": r["rule_id"],
            "severity": r["severity"],
            **{when: [[o["option"], o["available"]] for o in options_for(r["severity"], past, r["rule_id"])] for when, past in (("before", False), ("after", True))},
        }
        for r in rules
    ]


def settings_demo(root: Path) -> dict[str, Any]:
    """The same recorded responses judged with the tenant's own settings and with the pack's defaults."""
    from verigate import Oracle, load_pack
    from verigate.examples import api_upgrade
    from verigate.examples.demo import hand_cases

    pack = load_pack(root / "accelerator/packs/api_v2")
    own = {"name_order": "family_given"}
    cases = hand_cases(pack)
    rows = []
    for case in cases:
        observed = api_upgrade.execute_case(case, "v2-1.0", settings=own)
        verdicts = [Oracle(pack, settings=s).evaluate(case, observed)["qualification"] for s in (own, None)]
        rows.append([case["case_id"], verdicts[0] == "Passed", verdicts[1] == "Passed"])
    return {"cases": rows, "own": sum(r[1] for r in rows), "default": sum(r[2] for r in rows), "total": len(rows)}


def rounds(root: Path) -> list[dict[str, Any]]:
    result = []
    for name in ("EV-CLOUD-E2E-FIRST.20261212", "EV-CLOUD-E2E.20261212", "EV-CLOUD-E2E.20261225", "EV-CLOUD-E2E.20261227"):
        record = read_json(root, f"{AZURE}/{name}.json")
        steps = record["steps"]
        approval = next(s for s in steps if s["step"].startswith("CAB approves the Ready snapshot"))
        readiness_step = [s for s in steps if s["step"] == "federation readiness"][-1]
        finished = {(s["phase"], s["bank"]): s["qualification"] for s in steps if s["step"] == "run finished"}
        result.append(
            {
                "evidence": name,
                "bank_a": finished["baseline", "bank-a"],
                "bank_b": finished["remediation", "bank-b"],
                "readiness": readiness_step["readiness"],
                "approved": approval["status"] == 200,
                "verdict": record["verdict"],
            }
        )
    return result


def hidden_defects(root: Path, name: str) -> str:
    """Hidden defects found by the fixed list followed by the agent: four scenarios with a hidden defect, five runs each."""
    summary = read_json(root, f"{AZURE}/{name}.json")["a2_summary"]
    return f"{summary['hybrid:gpt-4.1-mini']['overall']['hidden_found_rate'] * 20:.0f}"


def kpis(root: Path) -> dict[str, Any]:
    oracle = read_json(root, f"{AZURE}/EV-ORACLE.20261227.json")["actual"]
    holdout = read_json(root, f"{AZURE}/EV-HOLDOUT.20261227.json")["summary"]["detection_rate"]
    suites = read_json(root, f"{LOCAL}/EV-MUTATION.json")["actual"]["payments"]
    all_tests = suites["mandatory+baseline_probes+derived"]
    cost = read_json(root, f"{AZURE}/EV-COST.20261227.json")["days"]
    monitor = read_json(root, f"{AZURE}/EV-MONITOR-CLOUD.20261227.json")["detection_latency_ms"]["p95"]
    access = [r["actual"] for r in read_json(root, f"{AZURE}/EV-ACCESS-CLOUD.20261227.json")["results"]]
    recovery = read_json(root, f"{AZURE}/EV-RECOVERY.20261227.json")["actual"]
    api = read_json(root, "accelerator/evidence/VG-DERIVED.json")["actual"]["domains"]["customer_api"]
    layers: dict[str, int] = {}
    for rule in read_json(root, "accelerator/packs/payments_iso20022/pack.json")["rules"]:
        layers[rule["layer"]] = layers.get(rule["layer"], 0) + 1
    research = (root / "docs/research/payment-rail-cases.md").read_text(encoding="utf-8")
    return {
        "mutants_detected": sum(bank["mutants_killed"] for bank in oracle.values()),
        "mutants_total": sum(bank["mutants_total"] for bank in oracle.values()),
        "false_rejects": sum(bank["false_rejects_on_correct_build"] for bank in oracle.values()),
        "mandatory": oracle["bank-b"]["mandatory_cases"],
        "bank_b_failed": oracle["bank-b"]["seeded_defect_build"]["failed"],
        "bank_b_passed": oracle["bank-b"]["mandatory_cases"] - oracle["bank-b"]["seeded_defect_build"]["failed"],
        "holdout": {name: f"{rate * 100:.0f}" for name, rate in holdout.items()},
        "hybrid": {"nov": hidden_defects(root, "EV-MODEL"), "dec12": hidden_defects(root, "EV-MODEL.20261212"), "dec27": hidden_defects(root, "EV-MODEL.20261227")},
        "faults": all_tests["mutants"] - all_tests["crashed"],
        "faults_missed_mandatory": suites["mandatory"]["survived"],
        "faults_missed_all": all_tests["survived"],
        "cost": {day[-2:]: f"{value['total']:.2f}" for day, value in cost.items()},
        "monitor_p95_s": f"{monitor / 1000:.1f}",
        "access_denied": access.count("denied"),
        "access_unclear": access.count("inconclusive"),
        "recovered": sum(r["final_status"] == "Completed" for r in recovery),
        "stopped": len(recovery),
        "parity": f"{read_json(root, f'{LOCAL}/EV-PARITY.json')['actual']['verdicts']:,}",
        "api_derived": api["derived_cases"],
        "api_failed": api["builds"]["v2-0.9"]["derived"]["counts"]["Failed"],
        "rules": sum(layers.values()),
        "format_rules": layers["L1"],
        "adrs": len({path.name[:7] for path in (root / "docs/adr").glob("ADR-*.md")}),
        "cases": len(set(re.findall(r"^\| \[(C\d+)\]", research, re.MULTILINE))),
        "surge_limit": next(x for x in reversed(SURGE) if drills(root)["banks"]["bank-b"]["runs"][f"surge_during_fallback@{x}"]["passed"]),
    }


def compute(root: Path = ROOT) -> dict[str, Any]:
    return {
        "drills": drills(root),
        "truncation": truncation(root),
        "readiness": readiness(),
        "monitoring": monitoring(root),
        "settings": settings_demo(root),
        "rounds": rounds(root),
        "kpi": kpis(root),
    }


def dump(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


# ---------------------------------------------------------------------- pages

# Word order differs between the languages, so inline elements are not compared in order; link targets are counted.
INLINE = {"a", "b", "br", "code", "em", "strong"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Page(HTMLParser):
    """Collects what both languages must share: elements, ids, data attributes and link targets."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.links: list[str] = []
        self.loads: list[str] = []
        self.skeleton: list[str] = []
        self.targets: Counter[str] = Counter()
        self.strings: dict[str, Any] = {}
        self.open: list[str] = []
        self.errors: list[str] = []
        self._strings = False
        self.feed(text)
        self.close()
        if self.open:
            self.errors.append(f"unclosed elements: {self.open}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag not in VOID:
            self.open.append(tag)
        if "id" in values:
            self.ids.append(values["id"])
        if "href" in values and tag == "a":
            self.links.append(values["href"])
        self.loads += [value for name, value in values.items() if (name == "src" or (tag == "link" and name == "href")) and re.match(r"(?:https?:)?//", value)]
        self._strings = tag == "script" and values.get("id") == "strings"
        if tag == "a" and "data-language" not in values:
            target = values.get("href", "")
            # Japanese headings have their own anchors, so only the file is compared.
            self.targets[target.partition("#")[0] if target.startswith("repo:") else target] += 1
        if tag in INLINE and "id" not in values:
            return
        shared = [f"{k}={v}" for k, v in sorted(values.items()) if k in ("id", "class", "for", "name", "value", "type") or (k.startswith("data-") and k != "data-label")]
        self.skeleton.append(" ".join([tag, *shared]))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self.open or self.open[-1] != tag:
            self.errors.append(f"line {self.getpos()[0]}: </{tag}> does not close {self.open[-1:] or 'anything'}")
        else:
            self.open.pop()
        self._strings = False

    def handle_data(self, data: str) -> None:
        if self._strings:
            self.strings = json.loads(data)


def localized(path: str, lang: str, files: set[str]) -> str:
    japanese = re.sub(r"(\.drawio\.svg|\.md)$", r".ja\1", path)
    return japanese if lang == "ja" and japanese in files else path


def resolve(target: str, lang: str, root: Path, files: set[str]) -> tuple[str, str | None]:
    """Returns the public URL of a `repo:` target and an error when the target or its anchor does not exist."""
    path, _, anchor = target.removeprefix("repo:").partition("#")
    path = localized(path, lang, files)
    folder = path.rstrip("/")
    is_folder = not path or any(name.startswith(folder + "/") for name in files)
    if path.startswith(check_docs.INTERNALS.as_posix()):
        return "", f"{target}: private documents must not be linked"
    if path not in files and not is_folder:
        return "", f"{target}: {path} does not exist in the repository"
    if anchor and anchor not in check_docs.heading_ids((root / path).read_text(encoding="utf-8")):
        return "", f"{target}: no heading #{anchor} in {path}"
    url = f"{REPOSITORY}/{'tree' if is_folder else 'blob'}/main/{folder}" if path else REPOSITORY
    return url + (f"#{anchor}" if anchor else ""), None


def inline(text: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text.strip())
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(text, quote=False))


def threat_rows(root: Path, lang: str) -> str:
    name = "docs/threat-model.ja.md" if lang == "ja" else "docs/threat-model.md"
    labels = ("脅威：", "残るリスク：") if lang == "ja" else ("Threat:", "Remaining risk:")
    none = "記録なし" if lang == "ja" else "None recorded"
    rows, group = [], ""
    for block in re.split(r"^(?=#{2,4} )", (root / name).read_text(encoding="utf-8"), flags=re.MULTILINE):
        heading = block.splitlines()[0]
        if match := re.match(r"### 3\.(\d)", heading):
            group = match[1]
        if not (match := re.match(r"#### (T\d+) (.+)", heading)):
            continue
        found = {label: re.search(rf"^- \*\*{re.escape(label)}\*\*\s*(.+)$", block, re.MULTILINE) for label in labels}
        texts = [inline(m[1]) if (m := found[label]) else none for label in labels]
        anchor = check_docs.slug(heading.removeprefix("#### "))
        rows.append(f'<tr data-group="{group}"><th scope="row"><a href="repo:docs/threat-model.md#{anchor}">{match[1]}</a> {inline(match[2])}</th><td>{texts[0]}</td><td>{texts[1]}</td></tr>')
    return "\n".join(rows)


def adr_rows(root: Path, lang: str) -> str:
    text = (root / ("docs/adr/README.ja.md" if lang == "ja" else "docs/adr/README.md")).read_text(encoding="utf-8")
    rows = []
    for number, name, decision, status in re.findall(r"^\| \[(\w{3})\]\(\./([^)]+?)(?:\.ja)?\.md\) \| (.+?) \| (.+?) \|$", text, re.MULTILINE):
        rows.append(f'<tr data-group="{number[0]}"><th scope="row"><a href="repo:docs/adr/{name}.md">{number}</a></th><td>{inline(decision)}</td><td>{inline(status)}</td></tr>')
    return "\n".join(rows)


def lookup(data: dict[str, Any], path: str) -> str:
    value: Any = data
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return str(value)


def expand(text: str, lang: str, data: dict[str, Any], root: Path, revision: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name == "threats":
            return threat_rows(root, lang)
        if name == "adrs":
            return adr_rows(root, lang)
        if name == "revision":
            return html.escape(revision)
        if name.startswith("asset:"):
            path = root / name.removeprefix("asset:")
            return f"data:{MIME[path.suffix]};base64,{base64.b64encode(path.read_bytes()).decode()}"
        return lookup(data, name)

    return re.sub(r"\{\{([\w:./-]+)\}\}", replace, text)


def assemble(body: str, lang: str, data: dict[str, Any], root: Path, files: set[str]) -> str:
    style = (root / "site/style.css").read_text(encoding="utf-8")
    script = (root / "site/app.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = f"default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    embedded = json.dumps({k: v for k, v in data.items() if k not in ("kpi", "rounds")}, separators=(",", ":")).replace("</", "<\\/")
    body = re.sub(r'href="(repo:[^"]*)"', lambda m: f'href="{resolve(m[1], lang, root, files)[0]}"', body)
    head = f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n<style>\n{style}</style>\n</head>'
    tail = f'<script type="application/json" id="data">{embedded}</script>\n<script>{script}</script>\n</body>'
    return body.replace("</head>", head, 1).replace("</body>", tail, 1)


def check(root: Path, pages: dict[str, str], files: set[str]) -> list[str]:
    errors: list[str] = []
    parsed = {lang: Page(text) for lang, text in pages.items()}
    for lang, page in parsed.items():
        where = f"site/page.{lang}.html"
        errors += [f"{where}: {e}" for e in page.errors]
        errors += [f"{where}: duplicate id {i}" for i in sorted({i for i in page.ids if page.ids.count(i) > 1})]
        errors += [f"{where}: loads {url} from another site" for url in page.loads]
        for link in page.links:
            if link.startswith("repo:"):
                _, error = resolve(link, lang, root, files)
                errors += [f"{where}: {error}"] if error else []
            elif link.startswith("#") and link[1:] not in page.ids:
                errors.append(f"{where}: no element with id {link[1:]}")
            elif not link.startswith(("#", "https://", "./", "../")):
                errors.append(f"{where}: unexpected link {link!r}")
        if "docs/internals" in pages[lang]:
            errors.append(f"{where}: mentions the private directory")
    en, ja = parsed["en"], parsed["ja"]
    for index, (a, b) in enumerate(zip_longest(en.skeleton, ja.skeleton)):
        if a != b:
            errors.append(f"the languages differ at element {index}: {a!r} (en), {b!r} (ja), after {en.skeleton[max(0, index - 3) : index]}")
            break
    if en.targets != ja.targets:
        errors.append(f"links differ: only en {dict(en.targets - ja.targets)}, only ja {dict(ja.targets - en.targets)}")
    if missing := sorted(en.strings.keys() ^ ja.strings.keys()):
        errors.append(f"strings in one language only: {missing}")
    return errors


def repository_files(root: Path) -> set[str]:
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root, check=True, capture_output=True).stdout
    return {name for name in listed.decode("utf-8").split("\0") if name and (root / name).is_file()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--data", action="store_true", help="regenerate site/data.json and stop")
    mode.add_argument("--check", action="store_true", help="check the sources without writing the pages")
    parser.add_argument("--out", type=Path, default=ROOT / "build/site")
    parser.add_argument("--revision", default="local", help="shown in the footer, for example the commit")
    args = parser.parse_args(argv)
    path = ROOT / "site/data.json"
    current = dump(compute())
    if args.data:
        path.write_text(current, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
        return 0
    if not path.is_file() or path.read_text(encoding="utf-8") != current:
        print("site/data.json is stale; run `uv run python tools/build_site.py --data`", file=sys.stderr)
        return 1
    data, files = json.loads(current), repository_files(ROOT)
    pages = {lang: expand((ROOT / f"site/page.{lang}.html").read_text(encoding="utf-8"), lang, data, ROOT, args.revision) for lang in PAGES}
    if errors := check(ROOT, pages, files):
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.check:
        print("site: both languages, links and data are consistent")
        return 0
    for lang, name in PAGES.items():
        target = args.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(assemble(pages[lang], lang, data, ROOT, files), encoding="utf-8")
        print(f"wrote {target} ({target.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
