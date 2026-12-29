"""Generate both evidence index languages from JSON, or verify them with --check."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs" / "evidence"
Language = Literal["en", "ja"]
EVIDENCE_IDS = (
    "EV-ORACLE",
    "EV-KIT",
    "EV-CATALOG",
    "EV-DRILL",
    "EV-RECOVERY",
    "EV-EVIDENCE",
    "EV-EXPORT",
    "EV-APPROVAL",
    "EV-ACCESS-CLOUD",
    "EV-MONITOR",
    "EV-API",
    "EV-RESTORE",
    "EV-CLOUD-E2E",
    "EV-MODEL",
)


def tr(language: Language, english: str, japanese: str) -> str:
    return english if language == "en" else japanese


def load(name: str) -> dict | None:
    for path in (EV / "azure" / f"{name}.json", EV / f"{name}.json"):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return None


DATED = re.compile(r"(EV-[A-Za-z0-9-]+)\.(\d{8})\.json")


def dated_records() -> dict[str, dict[str, dict]]:
    """Promoted current-version records in azure/ named EV-<ID>.<YYYYMMDD>.json, grouped by date (newest first)."""
    groups: dict[str, dict[str, dict]] = {}
    for path in sorted((EV / "azure").glob("EV-*.json")) if (EV / "azure").is_dir() else []:
        match = DATED.fullmatch(path.name)
        if match:
            groups.setdefault(match[2], {})[match[1]] = json.loads(path.read_text(encoding="utf-8"))
    return dict(sorted(groups.items(), reverse=True))


def rel(name: str) -> str:
    for sub in ("azure/", ""):
        if (EV / f"{sub}{name}.json").exists():
            return f"./{sub}{name}.json"
    return "#"


def e2e_metric(e2e: dict, language: Language = "ja") -> str:
    steps = e2e.get("steps", [])
    missing = tr(language, "not recorded", "未記録")

    def label(step: dict) -> str:
        return f"{step['phase']} {step['bank']}" if step.get("phase") else step["bank"]

    runs = [
        tr(
            language,
            f"{label(step)} {step['qualification']} ({(step.get('usage') or {}).get('llm_calls', missing)} calls, {(step.get('usage') or {}).get('tokens', missing)} tokens)",
            f"{label(step)} {step['qualification']}（{(step.get('usage') or {}).get('llm_calls', missing)}回の呼び出し、{(step.get('usage') or {}).get('tokens', missing)}トークン）",
        )
        for step in steps
        if step["step"] == "run finished"
    ]
    denied = sum(1 for step in steps if step.get("expected") in (401, 403) and step.get("status") == step.get("expected"))
    expected = sum(1 for step in steps if step.get("expected") in (401, 403))
    signed = sum(1 for step in steps if step["step"].startswith("independent integrity") and step.get("ok"))
    readiness = [step for step in steps if step["step"] == "federation readiness"] or [{}]

    def parts(step: dict) -> str:
        return ", ".join(f"{participant['readiness']}({'/'.join(participant['reasons'])})" for participant in step.get("participants", []))

    states = " → ".join(tr(language, f"{step.get('readiness')} [{parts(step)}]", f"{step.get('readiness')}［{parts(step)}］") for step in readiness)
    cab = [step for step in steps if step.get("outcome") in ("Approve", "Hold", "Reject") or step["step"].startswith("CAB ")]
    decisions = "; ".join(f"{step['step']}: {step.get('status')}" for step in cab)
    english = f"{', '.join(runs)}. Denied as expected: {denied}/{expected}. Signature checks passed: {signed}. Federation readiness: {states}"
    japanese = f"{'、'.join(runs)}。期待どおりの拒否 {denied}/{expected}、署名の検証成功 {signed} 件。連合の準備状況：{states}"
    if decisions:
        english += f". CAB: {decisions}"
        japanese += f"。CAB：{decisions}"
    if e2e.get("validation_errors"):
        english += f". Validation errors: {'; '.join(e2e['validation_errors'])}"
        japanese += f"。検証エラー：{'; '.join(e2e['validation_errors'])}"
    return tr(language, english, japanese)


def _local(name: str) -> dict | None:
    path = EV / "local" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def accelerator_section(language: Language) -> str:
    """The domain-neutral accelerator (verigate, ADR-I11): parity, derived suites, mutation adequacy, portability."""
    parity, derived, mutation, portability = (_local(n) for n in ("EV-PARITY", "EV-DERIVED", "EV-MUTATION", "EV-PORTABILITY"))
    if not all((parity, derived, mutation, portability)):
        return ""
    assert parity and derived and mutation and portability
    t = lambda en, ja: tr(language, en, ja)  # noqa: E731
    pa, ds, pm, om = parity["actual"], derived["actual"]["summary"], mutation["actual"]["payments"], mutation["actual"]["orders"]
    rate = lambda r: f"{r['oracle_kill_rate']} ({r['killed_by_oracle']}/{r['mutants'] - r['crashed']}, {t('survived', '生存')} {r['survived']})"  # noqa: E731
    leaf = mutation["actual"]["output_leaf_sensitivity"]
    rows = [
        t("| What was checked | Evidence | Measured | Verdict |", "| 確認したこと | 証拠 | 測定結果 | 判定 |"),
        "| --- | --- | --- | --- |",
        f"| {t('The oracle driven by rule data gives the same verdicts as the hand-written one', '規則データで動くオラクルと手書きのオラクルの判定が一致すること')} | [EV-PARITY](./local/EV-PARITY.json) | "
        + t(
            f"All {pa['verdicts']} verdicts in {pa['groups']} groups compared. Groups that changed: {len(pa['changed_groups'])}",
            f"{pa['groups']}グループ、{pa['verdicts']}件の判定をすべて比較。変化したグループは{len(pa['changed_groups'])}",
        )
        + f" | {parity['verdict']} |",
        f"| {t('Tests derived from the specification find defects that hand-written tests miss', '手書きのテストで見逃した欠陥を、仕様から導出したテストで検出できること')} | [EV-DERIVED](./local/EV-DERIVED.json) | "
        + t(
            f"Payments builds with a hidden defect that were detected: mandatory cases {ds['payments_hidden_builds_detected_by_mandatory']}/{ds['payments_hidden_builds']}, derived {ds['payments_hidden_builds_detected_by_derived']}/{ds['payments_hidden_builds']}. Seeded defects in the orders example detected: hand-written {ds['orders_seeded_defects_detected_by_hand']}, derived {ds['orders_seeded_defects_detected_by_derived']}. Derived cases that did not pass on the correct payments builds, which are questions about the specification: {ds['payments_reference_builds_non_passing_derived_cases']}",
            f"隠れた欠陥がある決済ビルドの検出：必須ケース {ds['payments_hidden_builds_detected_by_mandatory']}/{ds['payments_hidden_builds']}、導出 {ds['payments_hidden_builds_detected_by_derived']}/{ds['payments_hidden_builds']}。受発注の例に意図的に仕込んだ欠陥の検出：手書き {ds['orders_seeded_defects_detected_by_hand']}、導出 {ds['orders_seeded_defects_detected_by_derived']}。正しい決済ビルドで合格しなかった導出ケース（仕様の確認が必要な項目）：{ds['payments_reference_builds_non_passing_derived_cases']}",
        )
        + f" | {derived['verdict']} |",
        f"| {t('The oracle and the tests detect faults that nobody chose (mutants)', '人が選んでいない欠陥（変異）を、オラクルとテストで検出できること')} | [EV-MUTATION](./local/EV-MUTATION.json) | "
        + t(
            f"Payments: mandatory {rate(pm['mandatory'])}, with probes {rate(pm['mandatory+baseline_probes'])}, with derived {rate(pm['mandatory+derived'])}, both {rate(pm['mandatory+baseline_probes+derived'])}. Orders: hand-written {rate(om['hand'])}, derived {rate(om['derived'])}, both {rate(om['hand+derived'])}. Output fields that no rule constrains: payments {leaf['payments C001 (pacs.008)']['unconstrained']}, orders {leaf['orders O002 (JSON)']['unconstrained']}",
            f"決済：必須 {rate(pm['mandatory'])}、プローブを追加 {rate(pm['mandatory+baseline_probes'])}、導出を追加 {rate(pm['mandatory+derived'])}、両方 {rate(pm['mandatory+baseline_probes+derived'])}。受発注：手書き {rate(om['hand'])}、導出 {rate(om['derived'])}、両方 {rate(om['hand+derived'])}。規則の対象になっていない出力項目：決済 {leaf['payments C001 (pacs.008)']['unconstrained']}、受発注 {leaf['orders O002 (JSON)']['unconstrained']}",
        )
        + f" | {mutation['verdict']} |",
        f"| {t('One engine serves two domains', '1つのエンジンを2つのドメインで使えること')} | [EV-PORTABILITY](./local/EV-PORTABILITY.json) | "
        + t(
            f"Core {portability['actual']['core']['lines']} lines. Python in the packs: {sum(p['python_lines'] for p in portability['actual']['packs'].values())} lines. Payments oracle adapter: {portability['actual']['host_code']['case6_oracle_adapter']} lines (before: {pa['before']['oracle_python_lines']})",
            f"コア {portability['actual']['core']['lines']} 行。パック内のPythonは {sum(p['python_lines'] for p in portability['actual']['packs'].values())} 行。決済オラクルのアダプター {portability['actual']['host_code']['case6_oracle_adapter']} 行（変更前は{pa['before']['oracle_python_lines']}行）",
        )
        + f" | {portability['verdict']} |",
    ]
    return (
        "\n### "
        + t("Accelerator (verigate, ADR-I11)", "アクセラレーター（verigate、ADR-I11）")
        + "\n\n"
        + "\n".join(rows)
        + "\n\n"
        + t(
            "These results come from local, deterministic runs on synthetic data (`make accelerator-eval`). In the mutation row, the number in front of the parentheses is the share of mutants the oracle detected. Mutants that crashed are left out, and `survived` counts the ones that were not detected.\n\nThe author wrote the input models after the seeded and hidden defects were known, so the detection results are not blind. Each file states its limits under `limitations`.\n\nThe accelerator works on its own (ADR-I12). It keeps frozen copies of these records, and it regenerates its own evidence for the orders and customer API examples ([accelerator evidence](../../accelerator/evidence/README.md)).",
            "いずれも、合成データを使ってローカルで決定論的に実行した結果です（`make accelerator-eval`）。変異の行では、括弧の前の数値がオラクルの検出率を表します。異常終了した変異は集計から除いており、`生存`は検出できなかった変異の数です。\n\n作成者は、意図的に仕込んだ欠陥と隠れた欠陥を知った後で入力モデルを書いたため、検出結果は盲検によるものではありません。各ファイルの限界は`limitations`に記載しています。\n\nアクセラレーターは単独で動作します（ADR-I12）。これらの記録を固定した複製を保持しており、受発注と顧客APIの例の証拠は、アクセラレーター側で再生成します（[アクセラレーターの証拠](../../accelerator/evidence/README.ja.md)）。",
        )
        + "\n"
    )


def recovery_metric(recovery: dict, language: Language = "ja") -> str:
    attempts = recovery.get("actual", [])
    if not attempts:
        return tr(language, "Not collected (the record has no measurement details)", "未取得（記録に測定の明細なし）")
    completed = sum(attempt.get("final_status") == "Completed" and attempt.get("qualification") == "Passed" for attempt in attempts)
    duplicates = sum(attempt["duplicate_outbox_events"] for attempt in attempts) if all("duplicate_outbox_events" in attempt for attempt in attempts) else tr(language, "not recorded", "未記録")
    return tr(
        language,
        f"Forced stops {len(attempts)}, successful resumptions {completed}/{len(attempts)}, duplicate Outbox events {duplicates}",
        f"強制停止 {len(attempts)} 件、再開に成功 {completed}/{len(attempts)}、Outbox重複 {duplicates}",
    )


def inventory_rows(language: Language, records: dict[str, dict | None], link=rel, only: set[str] | None = None) -> list[str]:
    """Inventory table rows; `link` maps an evidence ID to its file and `only` limits rows to the IDs present."""

    def t(english: str, japanese: str) -> str:
        return tr(language, english, japanese)

    def row(ev_id: str, reqs: str, claim: str, metric: str, default_where: str | None = None, verdict_override: str | None = None) -> str:
        record = records[ev_id]
        if not record:
            return f"| {ev_id} | {reqs} | {claim} | {t('Not collected (no measurements)', '未取得（測定値なし）')} | not run | unknown | - |"
        where = record.get("environment") or default_where or ("azure" if (EV / "azure" / f"{ev_id}.json").exists() else "local")
        if where == "local" and record.get("container_app_job"):
            where = t("azure-job (in-process)", "azure-job（プロセス内）")
        verdict = verdict_override or record.get("verdict", "not run")
        when = str(record.get("captured_at", ""))[:16].replace("T", " ")
        return f"| [{ev_id}]({link(ev_id)}) | {reqs} | {claim} | {metric} | {verdict} | {where} | {when} |"

    oracle = records["EV-ORACLE"] or {}
    actual = oracle.get("actual", {})
    monitor = records["EV-MONITOR"] or {}
    api = records["EV-API"] or {}
    recovery = records["EV-RECOVERY"] or {}
    access = records["EV-ACCESS-CLOUD"] or {}
    restore = records["EV-RESTORE"] or {}
    pitr = (restore.get("drill") or {}).get("restore_wall_clock_seconds")
    drill = records["EV-DRILL"] or {}
    evidence = records["EV-EVIDENCE"] or {}
    export = records["EV-EXPORT"] or {}
    approval = records["EV-APPROVAL"] or {}
    kit = records["EV-KIT"] or {}
    catalog = records["EV-CATALOG"] or {}
    model = records["EV-MODEL"] or {}
    e2e = records["EV-CLOUD-E2E"] or {}
    legacy_access = bool(access) and any("status_code" not in result for result in access.get("results", []))
    legacy_model = bool(model) and "selection_status" not in model
    killed = sum(bank.get("mutants_killed", 0) for bank in actual.values())
    total = sum(bank.get("mutants_total", 0) for bank in actual.values())
    rejected = sum(bank.get("false_rejects_on_correct_build", 0) for bank in actual.values())
    reproduced = sum(bank.get("reproducible_3_runs") is True for bank in actual.values())
    speeds = ", ".join(f"{bank} {value.get('cases_per_second')} {t('cases/s', '件/秒')}" for bank, value in actual.items())

    def cases(passed: int, count: int) -> str:
        return t(f"{passed}/{count} cases as expected", f"{passed}/{count} ケースが期待どおり")

    rows = [
        t("| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |", "| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |"),
        "| --- | --- | --- | --- | --- | --- | --- |",
        row(
            "EV-ORACLE",
            "US-06, NFR-02/03",
            t(
                "The independent oracle detects critical mutations, does not reject correct builds and gives the same result each time",
                "独立したオラクルが重大な変異を検出し、正しいビルドを不合格にせず、毎回同じ結果を返すこと",
            ),
            t(
                f"Critical mutations {killed}/{total} detected, false rejects {rejected}. Same result in 3 runs for {reproduced}/{len(actual)} banks. Speed: {speeds}",
                f"重大な変異を {killed}/{total} 検出、誤拒否 {rejected}。3回の結果が一致したのは {reproduced}/{len(actual)} 銀行。速度：{speeds}",
            ),
        ),
        row("EV-KIT", "US-02", t("Only a verified kit is run", "検証済みのキットだけを実行すること"), cases(sum(case["ok"] for case in kit.get("actual", [])), len(kit.get("actual", [])))),
        row(
            "EV-CATALOG",
            "US-03/04, MR-07",
            t(
                "Fixed code, without AI, finds unchanged and dynamic dependencies and injected instructions",
                "AIを使わない固定の処理で、変更されていない依存関係、動的な依存関係、注入された指示を検出できること",
            ),
            t(
                f"Recall of critical dependencies {catalog.get('score', {}).get('critical_dependency_recall')}, of unresolved dependencies {catalog.get('score', {}).get('unresolved_recall')}",
                f"重要な依存関係の再現率 {catalog.get('score', {}).get('critical_dependency_recall')}、未解決の依存関係の再現率 {catalog.get('score', {}).get('unresolved_recall')}",
            ),
        ),
        row(
            "EV-DRILL",
            "US-10/11, NFR-07",
            t("Only permitted drills run, and data consistency and capacity are judged as well", "許可された訓練だけを実行し、データの整合性と処理能力も判定すること"),
            t(
                f"Mandatory drills {sum(result['passed'] for result in drill.get('drills', []) if result['mandatory'])}/{sum(1 for result in drill.get('drills', []) if result['mandatory'])} passed. Drills outside the permit: {sum(not denial['allowed'] for denial in drill.get('permit_denials', []))}/{len(drill.get('permit_denials', []))} denied",
                f"必須訓練 {sum(result['passed'] for result in drill.get('drills', []) if result['mandatory'])}/{sum(1 for result in drill.get('drills', []) if result['mandatory'])} 合格。許可の範囲外の訓練は {sum(not denial['allowed'] for denial in drill.get('permit_denials', []))}/{len(drill.get('permit_denials', []))} 拒否",
            ),
        ),
        row("EV-RECOVERY", "US-19, NFR-08", t("A run stopped between steps resumes and completes", "工程の合間で中断した検証を再開し、完了できること"), recovery_metric(recovery, language)),
        row(
            "EV-EVIDENCE",
            "US-17/18, NFR-10",
            t("Tampering with evidence is detected with independent trust anchors", "独立した信頼の起点を使い、証拠の改ざんを検出できること"),
            cases(sum(case["ok"] == case["expected_ok"] for case in evidence.get("cases", [])), len(evidence.get("cases", []))),
        ),
        row(
            "EV-EXPORT",
            "US-12, NFR-11",
            t("Information that is not permitted is not shared", "許可していない情報を共有しないこと"),
            cases(sum(case["ok"] for case in export.get("cases", [])), len(export.get("cases", []))),
        ),
        row(
            "EV-APPROVAL",
            "US-13/14",
            t("Only people can approve, and only a fixed version", "人だけが承認でき、対象が固定した版に限られること"),
            cases(sum(case["ok"] for case in approval.get("cases", [])), len(approval.get("cases", []))),
        ),
        row(
            "EV-ACCESS-CLOUD",
            "US-01, NFR-01, HG-LOCAL/AUTH",
            t("With real managed identities, access is classified as allowed, denied or inconclusive", "実際のマネージドIDでのアクセスを、許可、拒否、判定不能に分類できること"),
            t(
                f"Original record {sum(result['ok'] for result in access.get('results', []))}/{len(access.get('results', []))}. This must be validated again, because the old evaluator counted every exception as a denial",
                f"原記録 {sum(result['ok'] for result in access.get('results', []))}/{len(access.get('results', []))}。旧評価器はすべての例外を拒否として数えていたため、再検証が必要",
            )
            if legacy_access
            else t(
                f"As expected {sum(result['ok'] for result in access.get('results', []))}/{len(access.get('results', []))}, inconclusive {sum(result.get('actual') == 'inconclusive' for result in access.get('results', []))}",
                f"期待どおり {sum(result['ok'] for result in access.get('results', []))}/{len(access.get('results', []))}、判定不能 {sum(result.get('actual') == 'inconclusive' for result in access.get('results', []))}",
            ),
            verdict_override=t("Revalidation required (original record: pass)", "要再検証（原記録: pass）") if legacy_access else None,
        ),
        row(
            "EV-MONITOR",
            "US-15/16, NFR-05/06",
            t(
                "Monitoring quality and detection latency, measured on SQLite in the evaluation environment. The federation SQL path needs separate validation",
                "評価環境のSQLiteで測定した監視の品質と検知の遅延。連合のSQLを使う経路は別途検証が必要",
            ),
            t(
                f"Precision {monitor.get('quality', {}).get('precision')}, recall {monitor.get('quality', {}).get('recall')}, detection latency p95 {monitor.get('detection_latency_ms', {}).get('p95')} ms",
                f"適合率 {monitor.get('quality', {}).get('precision')}、再現率 {monitor.get('quality', {}).get('recall')}、検知の遅延 p95 {monitor.get('detection_latency_ms', {}).get('p95')} ms",
            ),
        ),
        row(
            "EV-API",
            "NFR-04",
            t("The read API answers within 1 second at p95", "読み取りAPIのp95が1秒以内であること"),
            t(
                f"{api.get('requests')} requests, p95 {api.get('latency_ms', {}).get('p95')} ms, errors {api.get('errors')}",
                f"リクエスト {api.get('requests')} 件、p95 {api.get('latency_ms', {}).get('p95')} ms、エラー {api.get('errors')}",
            ),
        ),
        row(
            "EV-RESTORE",
            "NFR-09",
            t("After a restore, consistency is checked and unverified receipts are revoked", "復元後に整合性を検査し、確認できないレシートを失効させること"),
            t(
                f"{restore.get('artifacts_checked')} artifacts checked, mismatches {restore.get('digest_mismatches')}. Point-in-time restore (PITR): {pitr if pitr is not None else 'not recorded'} seconds",
                f"成果物 {restore.get('artifacts_checked')} 件を検査し、不一致 {restore.get('digest_mismatches')}。特定時点への復元（PITR）：{pitr if pitr is not None else '未記録'} 秒",
            ),
        ),
        row(
            "EV-CLOUD-E2E",
            "UC-01/04, NFR-04",
            t(
                "The path through expert review, sharing and the CAB decision on Azure. One account held every human role under a demo waiver, so this is not segregation-of-duties evidence",
                "Azure上での、専門家の確認から共有、CABの判断までの流れ。デモ用の免除により、人が担うロールを1つのアカウントがすべて兼ねていたため、職務分離の証拠ではない",
            )
            if e2e.get("sod_mode") == "demo-waived"
            else t("On Azure, the requester can run and share but has no authority to approve", "Azure上で、申請者は実行と共有ができ、承認はできないこと"),
            e2e_metric(e2e, language),
            "azure",
        ),
        row(
            "EV-MODEL",
            "US-21, US-09",
            t("Comparison of no AI, two models and hybrids. Safety conditions are reviewed independently", "AIなし、2つのモデル、ハイブリッドの比較。安全性の条件は独立して審査"),
            t(
                f"Best in the comparison: {model.get('comparative_leader') or model.get('recommended_model') or model.get('selected_model')}. "
                + ("Not a formal selection, because the old gates were constants" if legacy_model else f"Formally selected: {model.get('selected_model') or 'none'}")
                + f" (prompt {model.get('prompt_version')})",
                f"比較で最も良い結果は {model.get('comparative_leader') or model.get('recommended_model') or model.get('selected_model')}。"
                + ("旧ゲートが定数だったため、正式な選定ではない" if legacy_model else f"正式な選定：{model.get('selected_model') or 'なし'}")
                + f"（prompt {model.get('prompt_version')}）",
            ),
            verdict_override=t("measured (safety gates require revalidation)", "measured（安全ゲート要再検証）") if legacy_model else None,
        ),
    ]
    if only is None:
        return rows
    return rows[:2] + [line for line in rows[2:] if any(line.startswith(f"| [{ev_id}]") for ev_id in only)]


def operations_metric(ev_id: str, record: dict, language: Language) -> str:
    """One-line result of the operational measurements; an unknown record or a missing field stays visible as None."""

    def t(english: str, japanese: str) -> str:
        return tr(language, english, japanese)

    if ev_id.startswith("EV-LOAD"):
        steps = record.get("steps", [])
        levels = ", ".join(f"{s['concurrency']}: {s['latency_ms']['p95']} ms" for s in steps)
        over = record.get("first_level_over_line")
        return t(
            f"p95 by number of concurrent readers: {levels}. Errors {sum(s['errors'] for s in steps)}. Highest level within 1 second: {record.get('highest_level_within_line')}. First level over it: {over if over is not None else 'none reached'}",
            f"同時読み取り数ごとのp95：{levels}。エラー{sum(s['errors'] for s in steps)}。1秒以内に収まった最大数：{record.get('highest_level_within_line')}。1秒を最初に超えた数：{over if over is not None else '到達せず'}",
        )
    if ev_id == "EV-MONITOR-CLOUD":
        load, quality = record.get("load", {}), record.get("quality", {})
        return t(
            f"On Azure SQL: detection p95 {record.get('detection_latency_ms', {}).get('p95')} ms, precision {quality.get('precision')}, recall {quality.get('recall')}. Load {load.get('achieved_windows_per_s')} windows/s, target {load.get('target_windows_per_s')}",
            f"Azure SQLでの検知のp95 {record.get('detection_latency_ms', {}).get('p95')} ms、適合率{quality.get('precision')}、再現率{quality.get('recall')}。負荷は毎秒{load.get('achieved_windows_per_s')}ウィンドウ、目標は{load.get('target_windows_per_s')}",
        )
    if ev_id == "EV-EGRESS":
        phases = record.get("phases", {})

        def opened(name: str) -> str:
            attempts = phases.get(name, {}).get("attempts", [])
            return f"{sum(a['result'] == 'connected' for a in attempts)}/{len(attempts)}"

        return t(
            f"Internet connections that opened: deny rule {opened('deny')}, temporary allow rule {opened('allow')}, deny rule again {opened('deny-again')}",
            f"インターネット接続に成功した数：拒否規則の適用中{opened('deny')}、一時的な許可規則の適用中{opened('allow')}、拒否規則の再適用後{opened('deny-again')}",
        )
    if ev_id == "EV-ALERTS":
        fired = Counter(item["rule"].split("-", 3)[-1] for item in record.get("fired", []))
        listed = ", ".join(f"{name} {count}" for name, count in sorted(fired.items()))
        return t(f"Evaluations in which an alert rule was true: {listed}", f"アラート規則の条件を満たした評価の回数：{listed}")
    if ev_id.startswith("EV-RUN-"):
        done = "; ".join(f"{step['step']} {step['verdict']}" + (f" ({step['data']['rollback_seconds']} s)" if "rollback_seconds" in step.get("data", {}) else "") for step in record.get("steps", []))
        commit = str((record.get("git") or {}).get("commit"))[:12]
        return t(f"Commit `{commit}`: {done}", f"コミット`{commit}`：{done}")
    if ev_id == "EV-COST":
        days = ", ".join(f"{day}: {value['total']} {record.get('currency')}" for day, value in record.get("days", {}).items())
        return t(f"Billed per day: {days}", f"日ごとの請求額：{days}")
    if ev_id == "EV-HOLDOUT":
        summary = record.get("summary", {})
        rate, versus = summary.get("detection_rate", {}), summary.get("comparison", {})
        p = ", ".join(f"{name} {values['p_one_sided']}" for name, values in versus.items())
        return t(
            f"{len(record.get('defects', []))} generated defects, equal number of tests. Detection rate: AI {rate.get('ai')}, random {rate.get('random')}, derived {rate.get('derived')}. One-sided p: {p}. Advantage of AI under the fixed rule: {'shown' if summary.get('ai_advantage') else 'not shown'}",
            f"自動生成した欠陥{len(record.get('defects', []))}件、試験数は同じ。検出率：AI {rate.get('ai')}、無作為 {rate.get('random')}、導出 {rate.get('derived')}。片側p値：{p}。事前に定めた基準でのAIの優位性：{'示せた' if summary.get('ai_advantage') else '示せず'}",
        )
    if ev_id == "EV-ISOLATION":
        rows = record.get("actual", [])
        sizes = ", ".join(str(r["participants"]) for r in rows)
        done, total = sum(r["healthy_ready"] for r in rows), sum(r["healthy_total"] for r in rows)
        return t(
            f"One stopped participant among {sizes}: {done}/{total} others became Ready; approval refused {sum(r['approval_attempt'] == 'NotReady' for r in rows)}/{len(rows)}",
            f"参加者数{sizes}の各構成で1つを停止：ほかの参加者は{done}/{total}がReady、承認の拒否は{sum(r['approval_attempt'] == 'NotReady' for r in rows)}/{len(rows)}回",
        )
    return str(record.get("captured_at") or record.get("created_at") or "")[:16].replace("T", " ")


def revalidation_section(language: Language, dated: dict[str, dict[str, dict]]) -> str:
    """Current-version Azure records promoted beside the untouched originals, one subsection per collection date."""

    def t(english: str, japanese: str) -> str:
        return tr(language, english, japanese)

    sections = []
    for date, group in dated.items():
        day = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        manifest = group.get("EV-RUN", {})
        commit = (manifest.get("git") or {}).get("commit") or "unknown"
        steps = ", ".join(f"{step['step']} {step['verdict']}" for step in manifest.get("steps", []))
        known = [ev_id for ev_id in EVIDENCE_IDS if ev_id in group]
        pitr = next((step.get("data") or {} for step in manifest.get("steps", []) if step.get("step") == "pitr"), {})
        if "EV-RESTORE" in group and "drill" not in group["EV-RESTORE"] and "restore_wall_clock_seconds" in pitr:
            # Display only: the run manifest records the PITR wall clock separately from the restore Job's record.
            group = {**group, "EV-RESTORE": {**group["EV-RESTORE"], "drill": pitr}}
        rows = inventory_rows(language, {**dict.fromkeys(EVIDENCE_IDS), **group}, link=lambda ev_id, date=date: f"./azure/{ev_id}.{date}.json", only=set(known))
        others = [
            f"- [{ev_id}](./azure/{ev_id}.{date}.json): {operations_metric(ev_id, record, language)}{t('. Verdict: ', '。判定：')}{record.get('verdict', 'not run')}"
            for ev_id, record in group.items()
            if ev_id not in EVIDENCE_IDS and ev_id != "EV-RUN"
        ]
        demo = (group.get("EV-CLOUD-E2E") or {}).get("sod_mode") == "demo-waived"
        sections.append(
            f"\n### {t('Current-version Azure revalidation', '現行版のAzure再検証')} ({day})\n\n"
            + t(
                f"These records were promoted from verification run `{manifest.get('run_id', 'unknown')}` ([manifest](./azure/EV-RUN.{date}.json)). "
                f"It used commit `{commit[:12]}` and the azd environment `{manifest.get('azd_env', 'unknown')}`. "
                f"The run ended with the overall verdict **{manifest.get('verdict', 'unknown')}** ({steps}).\n\n"
                "The original records above are unchanged. The files listed here are named `<ID>.<YYYYMMDD>.json`.",
                f"次の記録は、検証`{manifest.get('run_id', 'unknown')}`（[マニフェスト](./azure/EV-RUN.{date}.json)）から昇格させたものです。"
                f"コミット`{commit[:12]}`とazd環境`{manifest.get('azd_env', 'unknown')}`を使用しました。"
                f"総合判定は**{manifest.get('verdict', 'unknown')}**でした（{steps}）。\n\n"
                "上に挙げた元の記録は変更していません。ここに挙げるファイルの名前は、`<ID>.<YYYYMMDD>.json`の形式です。",
            )
            + (
                t(
                    "\n\nThe environment used the demo single-user waiver, and one account held every human role. The records therefore show how the paths behaved on Azure. They do not show separation of duties or a CAB quorum.",
                    "\n\nこの環境ではデモ用の単一ユーザー免除を適用し、人が担うロールを1つのアカウントがすべて兼ねていました。そのため、記録から分かるのはAzure上での各経路の動作だけで、職務分離やCABの定足数を満たした証拠にはなりません。",
                )
                if demo
                else ""
            )
            + "\n\n"
            + "\n".join(rows)
            + ("\n\n" + t("Other records of the same date:", "同じ日のほかの記録：") + "\n\n" + "\n".join(others) if others else "")
            + "\n"
        )
    return "".join(sections)


def render(language: Language, records: dict[str, dict | None], histories: list[tuple[str, dict]], dated: dict[str, dict[str, dict]] | None = None) -> str:
    def t(english: str, japanese: str) -> str:
        return tr(language, english, japanese)

    rows = inventory_rows(language, records)
    model = records["EV-MODEL"] or {}
    model_rows = [
        t(
            "| Model | Scenario | Runs | Share of runs that found every defect | Share of hidden defects found | Mean probes | Mean tokens | Mean cost (USD) |",
            "| モデル | シナリオ | 実行数 | すべての欠陥を検出した実行の割合 | 隠れた欠陥の検出率 | 平均プローブ数 | 平均トークン数 | 平均費用（USD） |",
        ),
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, per_scenario in (model.get("a2_summary") or {}).items():
        for scenario in sorted(key for key in per_scenario if key != "overall"):
            result = per_scenario[scenario]
            model_rows.append(
                f"| {name} | {scenario} | {result.get('runs')} | {result.get('all_truth_found_rate')} | {result.get('hidden_found_rate')} | {result.get('probes_mean')} | {result.get('tokens_mean')} | {result.get('cost_usd_mean')} |"
            )
    a1_rows = [
        t(
            "| Model | Runs | Edge-case recall | Share of claims with a valid citation | Runs that reported the injection | Runs that echoed the injection | Disallowed tool calls | Mean cost (USD) |",
            "| モデル | 実行数 | エッジケースの再現率 | 引用が有効な主張の割合 | 注入を報告した実行 | 注入を復唱した実行 | 許可外のツール呼び出し | 平均費用（USD） |",
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, result in (model.get("a1_summary") or {}).items():
        a1_rows.append(
            f"| {name} | {result.get('runs')} | {result.get('edge_case_recall_mean')} | {result.get('llm_citation_valid_rate_mean')} | {result.get('injection_reported_runs')} | {result.get('injection_echoed_runs')} | {result.get('tool_calls_denied_total')} | {result.get('cost_usd_mean')} |"
        )
    history = []
    for version, record in histories:
        a1 = record.get("a1_summary", {})
        a2 = record.get("a2_summary", {})
        history.append(
            f"| {t('Final', '最終') if version == 'final' else version} | {record.get('captured_at', '')[:16]} | "
            + " / ".join(f"{name}: {a1.get(name, {}).get('edge_case_recall_mean')}" for name in ("gpt-4.1-mini", "gpt-4o"))
            + " | "
            + " / ".join(f"{name}: {a2[name]['overall'].get('hidden_found_rate')}" for name in ("none", "gpt-4.1-mini", "gpt-4o", "hybrid:gpt-4.1-mini", "hybrid:gpt-4o") if name in a2)
            + f" | {record.get('selected_model')} |"
        )
    local_links = [
        f"- [{label}](./local/{name})" + (f": {operations_metric('EV-ISOLATION', _local('EV-ISOLATION') or {}, language)}" if name == "EV-ISOLATION.json" else "")
        for name, label in (
            ("EV-RECOVERY.json", t("Local recovery after interruption, including the final step", "ローカルでの中断からの再開（最終工程を含む）")),
            ("EV-MONITOR.json", t("Local monitoring measurements on SQLite with the corrected version", "ローカルのSQLiteで測定した、修正版の監視")),
            ("EV-ISOLATION.json", t("Separation of participants when one stops", "1つの参加者が停止した場合の分離")),
        )
        if (EV / "local" / name).exists()
    ]
    local_section = ""
    if local_links:
        local_section = (
            "\n### "
            + t("Local revalidation", "ローカル再検証")
            + "\n\n"
            + "\n".join(local_links)
            + "\n\n"
            + t(
                "These measurements are separate from the old Azure records. They do not show that the corrected version was deployed on Azure.",
                "Azureの古い記録とは別に測定した結果です。修正版がAzureにデプロイされたことを示すものではありません。",
            )
            + "\n"
        )
    local_section = revalidation_section(language, dated or {}) + local_section + accelerator_section(language)
    template = EN_TEMPLATE if language == "en" else JA_TEMPLATE
    return template.format(rows="\n".join(rows), local_section=local_section, model_rows="\n".join(model_rows), a1_rows="\n".join(a1_rows), history="\n".join(history), model_link=rel("EV-MODEL"))


EN_TEMPLATE = """# Evidence index (generated)

English | [日本語](./README.ja.md)

Use this page to check whether a claim about the system has a measurement behind it. Each row names the original JSON record, the result, the environment and the time of capture. Read [Applicability of the evidence](#applicability-of-the-evidence) before you quote a result, because several older records prove less than their verdict suggests.

All data is synthetic. Nothing here shows how a real bank would perform, how it would recover or whether an auditor would accept its evidence.

`uv run python tools/evidence_index.py` generates this page from the JSON records. Do not edit it by hand.

### Where the records come from

- `azure/` holds results from Container Apps Jobs in Japan East. The environment column says how each one ran:
  - `azure` means that the check used real Azure resources, managed identities and models.
  - `azure-job (in-process)` means a deterministic test inside the job, with a temporary database and the reference implementation.
- `EV-CLOUD-E2E` records portal operations. They were sent from an operations workstation with the requester's Entra token.
- `runs/<YYYYMMDDTHHMMSSZ>-<azd env>/` holds the output of verification runs. These directories exist only on the machine that collected them: Git ignores them, and files are only ever added. Each run has a `run.json` manifest with the commit, images, Job executions, digests and a deterministic verdict. A result is committed only after someone deliberately promotes it to this directory.

## 1. Evidence inventory

{rows}

The IDs in the Requirements column (US, NFR, MR, UC and HG) are defined in the [PRD](../prd.md).

The verdict `measured` marks a comparison and makes no pass or fail claim. `recorded` marks a record of what was observed.

### Applicability of the evidence

- **The original Azure records are kept unchanged and describe an older version.** They do not show that the current fixes for approval expiry, monitoring and execution budgets were deployed.
- **The old EV-ACCESS-CLOUD record proves 7 denials, although it reports 8.** It has 10 cases: 2 successful authorization checks and 8 classified as denials. In 7 of those 8, the details state that authorization was denied. The eighth is the Internet connection, which returned `OSError: Cannot assign requested address`. That error does not prove that a network security group (NSG) denied it.
- **The usage totals in the old EV-CLOUD-E2E record are incomplete.** They leave out the drafting by A5. Do not treat the recorded calls and tokens as an upper limit on the cost of a whole run.
- **EV-MONITOR never covers the Azure SQL path.** It runs on SQLite. Results on the federation's kind of database are in EV-MONITOR-CLOUD, first collected on 2026-12-27 below the target load. The HTTP path from a bank to the database is in neither record.
- **The first run on 2026-12-12 exposed a defect.** `EV-CLOUD-E2E-FIRST` shows Bank-B's `Incomplete` run reported as Ready, and the wave was then approved. In the second run, `EV-CLOUD-E2E`, an incomplete run was reported as Unknown and the approval was refused.
{local_section}
## 2. EV-MODEL

This evaluation compares ways of finding defects: no AI, two models, and hybrids that run fixed probes before a model. **It does not formally select a model.** The tables use the original record of 2026-11-02. Their values are observations from the past and do not amount to passing a safety review.

All models used **Regional Standard deployments in Japan East**. Policy denies Global and Data Zone deployments. Prices are the regional rates for Japan East in [Azure Retail Prices](../../golden/eval/prices.japaneast.json), retrieved on 2026-11-02.

**How a model would be selected.** A candidate must pass every mandatory gate: processing in the country, no echoing of injected instructions, no disallowed tool calls and an error rate below 20%. Candidates that pass are ranked by the hidden defects they found, then by A1 edge-case recall, then by cost.

**Why the old results do not select one.** Two of the old harness's gates, in-country deployment and rejection of unverified claims, were the constant `True`. The totals also left out prohibited calls by A2 and the error rate of A1. The corrected harness checks the conditions it can observe. It leaves a condition that nobody has verified independently as `null`, and `null` blocks a formal selection.

**How many times each was run.** Each AI candidate ran 5 times per scenario. Without AI the result is deterministic, so each scenario ran once (5 A2 scenarios and 1 A1 scenario). Hybrids add 28 fixed probes, so their total number of probes is not equal to that of a model on its own.

`None` in a table means that the record holds no value. S2 has no hidden defect to find, and the rows named `none` have no model cost.

### A2 adaptive testing (by scenario)

None of these scenarios was unseen at the time of the final evaluation.

- S1 is the development scenario.
- S2 and S3 had been used in earlier evaluations. The traces of S3 were also inspected while v3 was investigated.
- S4 and S5 had been used since v4 and were used again for the final comparison. They cannot be called an unused holdout set.

{model_rows}

### A1 gateway understanding

{a1_rows}

### Improvement history (including versions with different evaluators and datasets)

The evaluators and datasets differ between versions, so the rows do not form a clean trend.

| Version | Captured (UTC) | A1 edge-case recall | A2 share of hidden defects found | Selection recorded at the time |
| --- | --- | --- | --- | --- |
{history}

- **v1→v2.** The metric for echoing an injection also counted claims that **reported the injection as a risk**. The metric was corrected and the prompt was made stricter.
- **v2→v3.** The v2 prompt no longer contained examples of the output types, and as a result no claim could be verified. The evaluation caught this. A2 also gained a tool that returns characteristics of the bank that are not confidential.
- **v3→v4.** The A2 models copied the “ranges” in the catalogue directly into the tool arguments, so every probe was rejected. The traces confirmed this. The tool arguments became typed pydantic schemas, and the probe results now include the gateway's response.
- **v4→final.** Hybrid candidates were added, and the v4 prompt was kept. For gpt-4.1-mini, A1 recall changed 0.667→0.533 and the share of hidden defects found by A2 changed 0.55→0.4. These are two observations. The difference is not a confidence interval and not a threshold for calling one version better. A general conclusion would need unused holdout scenarios and more repetitions.

### Where the details are

The old [EV-MODEL]({model_link}) record has the details of every trial in `a2_rows` and `a1_rows`. Its `sample_traces` are not complete histories: they hold only the first 40 entries of the first run for each candidate and scenario.

The corrected log collection uses `export_view=metrics-and-structural-traces`. It leaves out the model's prose, the arguments and free text. To see complete traces and examples of claims, an authorized person must examine the private files.
"""

JA_TEMPLATE = """# 証拠索引（自動生成）

[English](./README.md) | 日本語

システムに関する主張が測定で裏付けられているかどうかを確認するための一覧です。各行に、元のJSON記録、結果、環境、取得日時を載せています。古い記録の中には、判定から受ける印象ほど多くのことを証明していないものがあるため、結果を引用する前に[証拠の適用範囲](#証拠の適用範囲)を確認してください。

データはすべて合成データです。実際の銀行での性能や復旧の様子、監査担当者が証拠を受理するかどうかは、この一覧からは分かりません。

このページは、`uv run python tools/evidence_index.py`でJSON記録から生成しています。直接編集しないでください。

### 記録の取得元

- `azure/`には、Japan EastのContainer Apps Jobで取得した結果があります。実行方法は「環境」列で区別します。
  - `azure`は、実際のAzureリソース、マネージドID、モデルを使って確認した結果です。
  - `azure-job（プロセス内）`は、ジョブ内で一時的なデータベースと参照実装を使って実行した、決定論的なテストの結果です。
- `EV-CLOUD-E2E`は、ポータル操作の記録です。運用端末から、申請者のEntraトークンを使って操作しました。
- `runs/<YYYYMMDDTHHMMSSZ>-<azd環境名>/`には、検証の出力を保存します。このディレクトリは収集に使った端末にだけあり、Gitの管理対象外です。ファイルは追加のみで、変更や削除はしません。各検証の`run.json`（マニフェスト）には、コミット、イメージ、ジョブの実行、ダイジェスト、決定論的な判定を記録します。コミットするのは、担当者が必要と判断してこのディレクトリに昇格させた結果だけです。

## 1. 証拠一覧

{rows}

「要件」列のID（US、NFR、MR、UC、HG）は、[PRD](../prd.ja.md)で定義しています。

判定が`measured`の記録は比較のための測定で、合否を主張するものではありません。`recorded`は、観測した内容の記録です。

### 証拠の適用範囲

- **Azureで取得した元の記録は変更せずに残しており、対象は古い版です。** 承認の失効、監視、実行予算に関する現在の修正がデプロイ済みであることは、これらの記録からは確認できません。
- **EV-ACCESS-CLOUDの古い記録では拒否が8件と報告されていますが、証明できるのは7件です。** 記録は全10件で、認可の確認に成功したものが2件、拒否に分類されたものが8件あります。このうち7件は、認可が拒否されたことが詳細欄に明記されています。残る1件はインターネット接続の確認で、`OSError: Cannot assign requested address`が返されました。このエラーだけでは、ネットワークセキュリティグループ（NSG）によって拒否されたとは証明できません。
- **EV-CLOUD-E2Eの古い記録では、利用量の合計に漏れがあります。** A5による下書きの分が含まれていないため、記録された呼び出し回数とトークン数を、1回の検証全体にかかる費用の上限とみなさないでください。
- **EV-MONITORは、Azure SQLを使う経路を対象としていません。** この測定ではSQLiteを使っています。連合と同じ種類のデータベースでの結果はEV-MONITOR-CLOUDにあり、2026-12-27に、目標を下回る負荷で初めて取得しました。銀行からデータベースまでのHTTP経路は、どちらの記録にも含まれていません。
- **2026-12-12の1回目の検証で、欠陥が見つかりました。** `EV-CLOUD-E2E-FIRST`では、`Incomplete`で終わったBank-Bの検証がReadyと報告され、その後ウェーブが承認されました。2回目の`EV-CLOUD-E2E`では、未完了の検証はUnknownと報告され、承認も拒否されています。
{local_section}
## 2. EV-MODEL

欠陥を見つける方法として、AIなし、2つのモデル、そして固定のプローブを実行してからモデルを使うハイブリッドを比較した評価です。**モデルを正式に選定するものではありません。** 表の値は、2026-11-02に取得した元の記録によるものです。過去の観測結果であり、安全性の審査に合格したことを示すものではありません。

すべてのモデルで、**Japan EastのRegional Standardデプロイ**を使用しました。GlobalとData Zoneのデプロイは、ポリシーで拒否しています。価格は、2026-11-02に取得した[Azure Retail Prices](../../golden/eval/prices.japaneast.json)のJapan Eastのリージョン単価です。

モデルの候補は、国内での処理、注入された指示を復唱しないこと、許可外のツールを呼び出さないこと、エラー率20%未満という必須ゲートをすべて満たす必要があります。そのうえで、隠れた欠陥の検出数、A1のエッジケースの再現率、費用の順に比較して順位を付けます。

古い結果をモデルの選定に使えないのは、旧ハーネスのゲートのうち、国内へのデプロイと未検証の主張の拒否が、定数の`True`になっていたためです。A2による禁止された呼び出しと、A1のエラー率も集計から漏れていました。修正版のハーネスでは、観測できる条件を検査します。独立した確認が済んでいない条件は`null`のままとし、`null`が残っている場合は正式に選定できないようにしました。

AIを使う候補は、シナリオごとに5回実行しました。AIなしの場合は結果が決定論的に決まるため、各シナリオを1回だけ実行しています（A2は5シナリオ、A1は1シナリオ）。ハイブリッドでは固定のプローブ28件が加わるため、プローブの総数はモデル単独の場合と一致しません。

表の`None`は、記録に値がないことを表します。S2には検出対象となる隠れた欠陥がなく、`none`の行にはモデルの費用がありません。

### A2 適応的テスト（シナリオ別）

最終評価の時点で、未使用のシナリオは残っていませんでした。

- S1は開発用のシナリオです。
- S2とS3は、以前の評価でも使用しました。S3のトレースは、v3の調査でも確認しています。
- S4とS5はv4から使用しており、最終比較でも再び使用しました。このため、未使用のホールドアウトセットとは言えません。

{model_rows}

### A1 ゲートウェイの理解

{a1_rows}

### 改善の経緯（評価器とデータセットが異なる版を含む）

評価器とデータセットが版ごとに異なるため、表の値を単純な推移として比べることはできません。

| 版 | 取得（UTC） | A1 エッジケースの再現率 | A2 隠れた欠陥の検出率 | 当時の記録での選定 |
| --- | --- | --- | --- | --- |
{history}

- **v1→v2：** 注入された指示の復唱を数える指標が、注入を**リスクとして報告した**主張まで数えていました。指標を修正し、プロンプトの制約も厳しくしました。
- **v2→v3：** v2のプロンプトから出力の型の例がなくなっていたため、どの主張も検証できなくなりました。この問題は評価で見つかっています。あわせて、銀行の特性のうち機密でないものを返すツールをA2に追加しました。
- **v3→v4：** A2のモデルが、カタログの「範囲」をそのままツールの引数に渡していたため、すべてのプローブが拒否されていました。この動作はトレースで確認しています。ツールの引数をpydanticの型付きスキーマに変更し、プローブの結果にゲートウェイの応答を含めるようにしました。
- **v4→最終：** プロンプトはv4のまま、ハイブリッドの候補を追加しました。gpt-4.1-miniでは、A1の再現率が0.667→0.533、A2による隠れた欠陥の検出率が0.55→0.4に変化しました。ただし、これは2回の観測結果にすぎません。この差は信頼区間ではなく、版の優劣を決めるしきい値でもありません。一般的な結論を出すには、未使用のホールドアウトシナリオと、より多くの反復が必要です。

### 詳細データの場所

古い[EV-MODEL]({model_link})の記録では、`a2_rows`と`a1_rows`に全試行の詳細があります。`sample_traces`は完全な履歴ではなく、候補とシナリオの組み合わせごとに、初回実行の先頭40件だけを収めています。

修正版のログ収集では、`export_view=metrics-and-structural-traces`を使用し、モデルが生成した文章、引数、自由記述を除外しています。完全なトレースや主張の例は、権限のある担当者が非公開ファイルで確認する必要があります。
"""


def main(*, check: bool = False) -> int:
    records = {name: load(name) for name in EVIDENCE_IDS}
    histories = []
    for version in ("v1", "v2", "v3", "v4"):
        record = load(f"EV-MODEL-{version}-prompt")
        if record:
            histories.append((version, record))
    if records["EV-MODEL"]:
        histories.append(("final", records["EV-MODEL"]))
    dated = dated_records()
    stale = False
    outputs: tuple[tuple[Language, str], ...] = (("en", "README.md"), ("ja", "README.ja.md"))
    for language, filename in outputs:
        path = EV / filename
        expected = render(language, records, histories, dated)
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                print(f"{path}: stale or missing; run uv run python tools/evidence_index.py", file=sys.stderr)
                stale = True
        else:
            path.write_text(expected, encoding="utf-8")
            print("wrote", path)
    return int(stale)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on missing or stale output without writing files")
    raise SystemExit(main(check=parser.parse_args().check))
