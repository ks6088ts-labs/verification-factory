"""Build the public white paper (GitHub Pages): one self-contained HTML file per language.

`site/page.en.html` and `site/page.ja.html` hold the text, `site/style.css` the shared look and `site/images/` the
pictures. The page has no script, tabs or buttons: the contents are plain links, and one checkbox switches the dark
default to light with CSS alone. Measured numbers are never typed by hand where
`site/data.json` has them: `--data` computes that file from the code of this repository and from the evidence JSON.

Usage:
    uv run python tools/build_site.py --data    # regenerate site/data.json
    uv run python tools/build_site.py           # check everything, then write build/site/
    uv run python tools/build_site.py --check   # check only

Page syntax:
    href="repo:docs/prd.md#anchor"   a file of this repository; the target and the anchor must exist. The Japanese page
                                     links to the `.ja.md` sibling when there is one
    {{kpi.mandatory}}                a value from site/data.json
    {{asset:docs/images/x.png}}      a data URI
    {{revision}}                     the commit that the page was built from
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime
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
COVER = "site/images/cover.jpg"  # the picture that other sites show next to a link
MIME = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".webp": "image/webp"}


def read_json(root: Path, name: str) -> Any:
    return json.loads((root / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- data


def note(root: Path) -> dict[str, Any]:
    """The payment note of one mandatory case, before and after the faulty build of Bank-B's gateway."""
    from lxml import etree

    from factory.iso.legacy import LegacyTransfer
    from factory.sut.gateway import Gateway

    with (root / "kit/cases/templates.jsonl").open(encoding="utf-8") as lines:
        transfer = next(c["input"] for c in map(json.loads, lines) if c["template_id"] == "B001")
    transfer["debtor"]["bic"], transfer["creditor"]["bic"] = "BKBBJPJTXXX", "BKAAJPJTXXX"
    document = etree.fromstring(Gateway("gw-b-1.3").convert(LegacyTransfer.model_validate(transfer)).encode())
    kept = "".join(e.text or "" for name in ("Ustrd", "AddtlRmtInf") for e in document.iter("{*}" + name))
    full = " ".join(transfer["remittance"])
    if not full.startswith(kept):
        raise ValueError("the faulty build no longer cuts the end of the note; the page describes that fault")
    return {"kept": kept, "lost": full[len(kept) :], "full_length": len(full), "kept_length": len(kept), "lost_length": len(full) - len(kept)}


def kpis(root: Path) -> dict[str, Any]:
    oracle = read_json(root, f"{AZURE}/EV-ORACLE.20261231-azure.json")["actual"]
    bank_b = oracle["bank-b"]
    banks = [oracle["bank-a"], bank_b]
    holdout = read_json(root, f"{AZURE}/EV-HOLDOUT.20261231.json")
    cost = read_json(root, f"{AZURE}/EV-COST.20261227.json")["days"]["2026-12-26"]
    monitor = read_json(root, f"{AZURE}/EV-MONITOR-CLOUD.20261231-azure.json")
    access = [r for r in read_json(root, f"{AZURE}/EV-ACCESS-CLOUD.20261231-azure.json")["results"] if r["probe"].startswith(("other bank", "federation"))]
    approval = read_json(root, f"{AZURE}/EV-APPROVAL.20261231-azure.json")["cases"]
    parity = read_json(root, f"{LOCAL}/EV-PARITY.json")["actual"]
    failed = bank_b["seeded_defect_build"]["failed"]
    return {
        "mandatory": bank_b["mandatory_cases"],
        "bank_b_failed": failed,
        "bank_b_passed": bank_b["mandatory_cases"] - failed,
        "ai": f"{holdout['summary']['detection_rate']['ai'] * 100:.0f}",
        "random": f"{holdout['summary']['detection_rate']['random'] * 100:.0f}",
        "ai_older": f"{holdout['reference']['summary']['detection_rate']['ai'] * 100:.0f}",
        "random_older": f"{holdout['reference']['summary']['detection_rate']['random'] * 100:.0f}",
        "defects_new": len(holdout["defects"]),
        "defects": sum(b["mutants_total"] for b in banks),
        "defects_found": sum(b["mutants_killed"] for b in banks),
        "false_rejects": sum(b["false_rejects_on_correct_build"] for b in banks),
        "forbidden": len(access),
        "forbidden_refused": sum(r["actual"] == "denied" for r in access),
        "approval": len(approval),
        "approval_ok": sum(c["ok"] for c in approval),
        "cost": f"{cost['total']:.2f}",
        "cost_containers": f"{cost['services']['Azure Container Apps']:.2f}",
        "cost_logs": f"{cost['services']['Log Analytics']:.2f}",
        "monitor_p95_s": f"{monitor['detection_latency_ms']['p95'] / 1000:.1f}",
        "monitor_problems": len(monitor["truth"]),
        "parity": f"{parity['verdicts']:,}",
        "judge_lines": parity["before"]["oracle_python_lines"],
    }


def azure_rounds(root: Path) -> dict[str, Any]:
    """What the end-to-end rounds, the restore and the load test on Azure showed."""
    names = ("EV-CLOUD-E2E-FIRST.20261212", "EV-CLOUD-E2E.20261212", "EV-CLOUD-E2E.20261225", "EV-CLOUD-E2E.20261227")
    rounds = [read_json(root, f"{AZURE}/{name}.json") for name in names]
    steps = [step for r in rounds for step in r["steps"]]
    runs = [step["qualification"] for step in steps if step["step"] == "run finished"]
    load = read_json(root, f"{AZURE}/EV-LOAD.20261231-azure.json")
    best = next(step for step in load["steps"] if step["concurrency"] == load["highest_level_within_line"])
    pitr = next(step for step in read_json(root, f"{AZURE}/EV-RUN.20261231-azure.json")["steps"] if step["step"] == "pitr")
    return {
        "rounds": len(rounds),
        "rounds_passed": sum(r["verdict"] == "pass" for r in rounds),
        "runs": len(runs),
        "runs_finished": sum(q in ("Passed", "Failed") for q in runs),
        "runs_stopped": sum(q == "Incomplete" for q in runs),
        "not_ready_refused": sum(step["step"].startswith("CAB approval of a NotReady") and step.get("status") == 409 for step in steps),
        "signatures": sum(step["step"].startswith("independent integrity") and bool(step.get("ok")) for step in steps),
        "restore_s": pitr["data"]["restore_wall_clock_seconds"],
        "load_requests": f"{sum(step['requests'] for step in load['steps']):,}",
        "load_errors": sum(step["errors"] for step in load["steps"]),
        "load_readers": load["highest_level_within_line"],
        "load_p95_ms": round(best["latency_ms"]["p95"]),
    }


def comparison(root: Path) -> dict[str, Any]:
    """The AI comparison in percent and percentage points, from EV-ANALYSIS."""
    record = read_json(root, f"{LOCAL}/EV-ANALYSIS.json")

    def points(value: float) -> str:
        return f"{value * 100:+.1f}".replace("-", "−")

    def row(name: str, result: dict[str, Any]) -> dict[str, Any]:
        lead = result["lead_of_ai"]["random"]
        cost = result["cost_usd_per_run"]
        return {
            "name": name,
            "ai": f"{result['detection']['ai']['mean'] * 100:.0f}",
            "random": f"{result['detection']['random']['mean'] * 100:.0f}",
            "tests": f"{result['extra_tests_mean']:.1f}",
            "lead": points(lead["mean"]),
            "low": points(lead["ci95"][0]),
            "high": points(lead["ci95"][1]),
            "cost": f"{cost:.2f}" if cost >= 0.01 else f"{cost:.3f}",
        }

    unused, course = record["unused_defects"], record["course"]
    newest = next(iter(unused.values()))
    curves = next(iter(course["curves"].values()))
    known = sorted(record["defects_with_known_results"].items(), key=lambda item: -item[1]["detection"]["ai"]["mean"])
    return {
        "unused": [row(*item) for item in unused.items()],
        "known": [row(*item) for item in known],
        "found_runs": newest["runs_that_found_the_defect"],
        "runs": newest["runs"],
        "every_run": newest["defects_found_in_every_run"],
        "derived": f"{newest['detection']['derived']['mean'] * 100:.0f}",
        "derived_blind": record["derived_suite"]["defects_that_none_of_its_tests_can_find"],
        "ceiling": f"{newest['largest_possible_lead_over_random'] * 100:.1f}",
        "ahead_from": course["ai_stays_ahead_of_random_from_test"],
        "random_needs": course["random_tests_needed_for_the_final_rate_of_ai"],
        "saved": course["random_tests_needed_for_the_final_rate_of_ai"] - 60,
        "sources": len(set(re.findall(r"^\| (Q09-S\d+) ", (root / "docs/research/Q09_testing_and_llm_evaluation.md").read_text(encoding="utf-8"), re.M))),
        "at24_ai": f"{curves['ai'][24] * 100:.0f}",
        "at24_random": f"{curves['random'][24] * 100:.0f}",
        "seconds": f"{newest['seconds_mean']:.0f}",
        "per_find": f"{newest['cost_usd_per_run_that_found_the_defect']:.2f}",
    }


def scaling(root: Path) -> dict[str, Any]:
    """How reading, monitoring and model use behaved under load, and how long Azure Monitor took to notify."""
    load = read_json(root, f"{AZURE}/EV-LOAD.20261231-azure.json")["steps"]
    monitor = read_json(root, f"{AZURE}/EV-MONITOR-CLOUD.20261231-azure.json")
    replay = read_json(root, f"{AZURE}/EV-MONITOR.20261227.json")
    alerts = read_json(root, f"{AZURE}/EV-ALERTS.20261227.json")
    newest = next(iter(read_json(root, f"{LOCAL}/EV-ANALYSIS.json")["unused_defects"].values()))
    quota = re.search(r'"gpt-6\.3-astra"\s*=\s*\{[^}]*capacity = (\d+)', (root / "infra/variables.tf").read_text(encoding="utf-8"))
    if quota is None:
        raise ValueError("infra/variables.tf no longer gives the capacity of the default model")
    per_minute = newest["tokens_mean"] / newest["seconds_mean"] * 60

    def delay(rule: str, happened: str) -> int:
        fired = [datetime.fromisoformat(a["fired_at"]) for a in alerts["fired"] if a["rule"].endswith(rule)]
        start = datetime.fromisoformat(happened)
        return round((min(f for f in fired if f >= start) - start).total_seconds())

    unknown = next(e for e in alerts["chain_lost_window_20261225"]["events"] if e["event"] == "monitor.alert")
    stopped = alerts["chain_agent_stopped_20261227"]["events"][0]
    return {
        "readers": [{"n": s["concurrency"], "rate": round(s["requests_per_s"]), "p95": f"{s['latency_ms']['p95'] / 1000:.2f}", "errors": s["errors"]} for s in load],
        "monitor_rate": f"{monitor['load']['achieved_windows_per_s']:.0f}",
        "monitor_target": monitor["load"]["target_windows_per_s"],
        "replay_rate": f"{replay['load']['achieved_windows_per_s']:.0f}",
        "replay_p95_s": f"{replay['detection_latency_ms']['p95'] / 1000:.1f}",
        "tokens_per_minute": f"{round(per_minute, -3):,.0f}",
        "quota": f"{int(quota[1]) * 1000:,}",
        "agents_at_once": f"{int(quota[1]) * 1000 / per_minute:.1f}",
        "notify_unknown_s": delay("cutover-hold", unknown["TimeGenerated"]),
        "notify_stopped_s": delay("work-stopped", stopped["TimeGenerated"]),
        "rules_fired": len({a["rule"] for a in alerts["fired"]}),
    }


def shared_defects(record: dict[str, Any], points: Callable[[float], str], percent: Callable[[float], str]) -> dict[str, Any]:
    """Five models on the defects that all of them could test, against one value for random choice with 60 tests."""

    def lead(result: dict[str, Any]) -> dict[str, str]:
        return {"lead": points(result["mean"]), "low": points(result["ci95"][0]), "high": points(result["ci95"][1])}

    chance = record["random_with_60_tests"]
    best, second = list(record["models"])[:2]
    top_two = record["gaps_between_neighbouring_models"][f"{best} minus {second}"]
    return {
        "defects": len(record["ids"]),
        "random60": percent(chance["mean"]),
        "random60_all": percent(record["random_with_60_tests_on_all_defects"]),
        "random12": f"{chance['curve'][12] * 100:.0f}",
        "random24": f"{chance['curve'][24] * 100:.0f}",
        "top_two": {
            "at24": lead(top_two["after_24_tests"]),
            "at60": lead(top_two["after_60_tests"]),
            "second_ahead_at24": top_two["after_24_tests"]["repetitions_with_the_second_ahead"],
        },
        "models": [
            {
                "name": name,
                "tests": row["extra_tests_mean"],
                "ai": percent(row["ai"]),
                "random": percent(row["random"]),
                "at24": f"{row['curve'][24] * 100:.0f}",
                "note_median": row["first_find"]["payment_note"]["median"],
                "address_median": row["first_find"]["address"]["median"],
                **lead(row["lead_over_random_with_60_tests"]),
            }
            for name, row in record["models"].items()
        ],
    }


def deployed(root: Path) -> dict[str, Any]:
    """The comparison and the end-to-end rounds inside the environment of 2026-12-31, from EV-ANALYSIS-AZURE."""
    record = read_json(root, f"{LOCAL}/EV-ANALYSIS-AZURE.json")
    fixed = [read_json(root, f"{AZURE}/{name}.20261231-azure.json") for name in ("EV-MODEL", "EV-MODEL-GPT-6-2-SOL", "EV-MODEL-GPT-5-4-MINI")]
    hidden = {name: values["overall"]["hidden_found_rate"] for f in fixed for name, values in f["a2_summary"].items()}

    def points(value: float) -> str:
        return "0.0" if abs(value) < 0.0005 else f"{value * 100:+.1f}".replace("-", "−")

    def view(result: dict[str, Any]) -> dict[str, Any]:
        lead = result["lead_of_ai"]["random"]
        return {
            "defects": result["defects"],
            "tests": result["extra_tests_mean"],
            "ai": f"{result['detection']['ai']['mean'] * 100:.1f}",
            "random": f"{result['detection']['random']['mean'] * 100:.1f}",
            "lead": points(lead["mean"]),
            "low": points(lead["ci95"][0]),
            "high": points(lead["ci95"][1]),
        }

    models = []
    for name, result in record["models"].items():
        cost = result["defects_without_a_refusal"]["cost_usd_per_run"]
        models.append(
            {
                "name": name,
                "all": view(result),
                "clean": view(result["defects_without_a_refusal"]),
                "refused": result["runs_whose_model_refused_the_request"],
                "runs": result["runs"],
                "cost": f"{cost:.2f}" if cost >= 0.01 else f"{cost:.3f}",
                "seconds": f"{result['waiting']['agent_run_seconds']['p50']:.0f}",
                "hidden": f"{hidden[f'hybrid:{name}'] * 20:.0f}/20" if f"hybrid:{name}" in hidden else "–",
            }
        )

    def trip(result: dict[str, Any]) -> dict[str, Any]:
        review, verdict = result["seconds_until_the_expert_can_review"], result["seconds_from_resume_to_verdict"]
        return {
            "rounds": result["rounds"],
            "passed": result["rounds_passed"],
            "runs": result["runs"],
            "right": result["runs_with_the_expected_verdict"],
            "review_s": review["p50"],
            "verdict_s": verdict["p50"],
            "tokens": f"{round(result['tokens_mean'], -3):,.0f}",
            "cost": f"{result['cost_usd_per_run']:.2f}",
        }

    waiting = record["models"][record["decision"]["model"]]["waiting"]["call_seconds"]
    percent = lambda value: f"{value * 100:.1f}".removesuffix(".0")  # noqa: E731
    talk = record["discussion"]
    alone = record["models"][record["decision"]["model"]]["defects_without_a_refusal"]
    suite, second = talk["whole_derived_suite_first"]["azure_without_refusals"], talk["faulty_build_end_to_end"]["second_defect_alone"]
    return {
        "rarity": {
            name: {
                "defects": row["defects"],
                "runs": row["runs"],
                "found": row["runs_that_found_the_defect"],
                "ai": percent(row["ai"]),
                "random": percent(row["random"]),
            }
            for name, row in zip(("rare", "middle", "easy"), talk["by_rarity"]["azure_without_refusals"], strict=True)
        },
        "suite_first": {
            "defects": suite["defects"],
            "suite": suite["whole_derived_suite"],
            "always": alone["defects_found_in_every_run"],
            "ai": percent(suite["expected_detection"]["whole_derived_suite_then_agent"]),
            "random": percent(suite["expected_detection"]["whole_derived_suite_then_random"]),
        },
        "shared": shared_defects(talk["defects_that_every_model_could_test"], points, percent),
        "second_defect": {"grid": second["grid_tests_that_notice_it"].split("/")[0], "of": second["grid_tests_that_notice_it"].split("/")[1]},
        "models": models,
        "with_ai": trip(record["end_to_end"]["hybrid"]),
        "without_ai": trip(record["end_to_end"]["baseline"]),
        "ahead_from": record["course"]["ai_stays_ahead_of_random_from_test"],
        "call_p50_s": waiting["p50"],
    }


def compute(root: Path = ROOT) -> dict[str, Any]:
    return {"deployed": deployed(root), "note": note(root), "kpi": kpis(root), "azure": azure_rounds(root), "ai": comparison(root), "scale": scaling(root)}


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
        self.open: list[str] = []
        self.errors: list[str] = []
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
        if tag in ("script", "button"):
            self.errors.append(f"line {self.getpos()[0]}: <{tag}> is not allowed; the page only has to be read")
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


def lookup(data: dict[str, Any], path: str) -> str:
    value: Any = data
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return str(value)


def expand(text: str, data: dict[str, Any], root: Path, revision: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name == "revision":
            return html.escape(revision)
        if name.startswith("asset:"):
            path = root / name.removeprefix("asset:")
            content = path.read_bytes()
            if path.name.endswith(".drawio.svg"):  # the editable source inside the file is half of its size and never shown
                content = re.sub(rb' content="[^"]*"', b"", content, count=1)
            return f"data:{MIME[path.suffix]};base64,{base64.b64encode(content).decode()}"
        return html.escape(lookup(data, name))

    return re.sub(r"\{\{([\w:./-]+)\}\}", replace, text)


def assemble(body: str, lang: str, root: Path, files: set[str]) -> str:
    style = (root / "site/style.css").read_text(encoding="utf-8")
    policy = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    body = re.sub(r'href="(repo:[^"]*)"', lambda m: f'href="{resolve(m[1], lang, root, files)[0]}"', body)
    return body.replace("</head>", f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n<style>\n{style}</style>\n</head>', 1)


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
    pages = {lang: expand((ROOT / f"site/page.{lang}.html").read_text(encoding="utf-8"), data, ROOT, args.revision) for lang in PAGES}
    if errors := check(ROOT, pages, files):
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.check:
        print("site: both languages, links and data are consistent")
        return 0
    for lang, name in PAGES.items():
        target = args.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(assemble(pages[lang], lang, ROOT, files), encoding="utf-8")
        print(f"wrote {target} ({target.stat().st_size // 1024} KB)")
    shutil.copyfile(ROOT / COVER, args.out / "cover.jpg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
