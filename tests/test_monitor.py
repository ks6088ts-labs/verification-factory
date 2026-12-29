"""US-15/16, NFR-05/06."""

from __future__ import annotations

from datetime import timedelta

import pytest

from factory.auth import Principal
from factory.canonical import utcnow
from factory.contracts import SharedMetricWindow
from factory.db import AlertRow, Database, FedBase, MetricWindowRow, WaveRow
from factory.monitor.engine import MonitorEngine, ingest_window, options_for, record_monitor_decision


def _engine(tmp_path, explainer=None):
    from factory.config import get_settings
    from factory.db import SnapshotRow
    from factory.federation.service import rollback_criteria

    db = Database(f"sqlite:///{tmp_path / 'm.db'}", FedBase)
    db.create_all()
    with db.session() as s:
        payload = {"participants": [], "rollback_criteria": rollback_criteria(get_settings().kit_dir), "cab_quorum": 2}
        s.add(SnapshotRow(snapshot_id="snap-w", wave_id="W", version=1, digest="0" * 64, payload=payload, status="Approved", created_by="pmo", expires_at=utcnow() + timedelta(days=1)))
        s.add(WaveRow(wave_id="W", name="W", status="Approved", current_snapshot_id="snap-w"))

    return db, MonitorEngine(db, get_settings().kit_dir, ["P1", "P2"], explainer)


def _w(p, seq, sent=500, rej=0, **kw):
    now = utcnow()
    return SharedMetricWindow(
        event_id=f"{p}-{seq}",
        participant_id=p,
        seq=seq,
        rule_version="1.0.0",
        window_start=now - timedelta(seconds=5),
        window_end=now,
        event_time=now,
        collected_time=now,
        sent_count=sent,
        unexpected_reject_count=rej,
        loss_count=0,
        duplicate_count=kw.get("dup", 0),
        integrity_anomaly_count=0,
        suppressed=kw.get("suppressed", False),
    )


def _alerts(db):
    with db.session() as s:
        return [(a.rule_id, a.target, a.severity, a.explanation_status) for a in s.query(AlertRow)]


def test_reject_rule_needs_three_consecutive_windows(tmp_path):
    db, eng = _engine(tmp_path)
    for i, rej in enumerate([20, 20, 0, 20, 20], start=1):
        ingest_window(db, _w("P1", i, rej=rej))
        ingest_window(db, _w("P2", i))
    eng.tick()
    assert not [a for a in _alerts(db) if a[0] == "MON-REJ-01"]
    ingest_window(db, _w("P1", 6, rej=20))
    eng.tick()
    assert ("MON-REJ-01", "P1", "Hold", "NotConfigured") in _alerts(db)


def test_duplicates_and_open_alert_suppression(tmp_path):
    db, eng = _engine(tmp_path)
    assert ingest_window(db, _w("P1", 1, dup=1)) is True
    assert ingest_window(db, _w("P1", 1, dup=1)) is False
    ingest_window(db, _w("P1", 2, dup=1))
    eng.tick()
    eng.tick()
    assert [a[0] for a in _alerts(db)].count("MON-INT-01") == 1


def test_suppressed_or_gap_is_unknown_never_normal(tmp_path):
    db, eng = _engine(tmp_path)
    ingest_window(db, _w("P1", 1))
    ingest_window(db, _w("P1", 2, sent=None, rej=None, suppressed=True))
    ingest_window(db, _w("P1", 5))
    eng.tick()
    reasons = {(a[0], a[2]) for a in _alerts(db)}
    assert ("MON-DATA-01", "Unknown") in reasons


@pytest.mark.parametrize(
    "changes",
    [
        {"unexpected_reject_count": None},
        {"loss_count": None},
        {"duplicate_count": None},
        {"integrity_anomaly_count": None},
        {"loss_count": -1},
        {"rule_version": "unsupported"},
    ],
)
def test_partial_or_invalid_window_is_unknown(tmp_path, changes):
    db, engine = _engine(tmp_path)
    ingest_window(db, _w("P1", 1).model_copy(update=changes))
    engine.tick()
    assert ("MON-DATA-01", "P1", "Unknown", "NotConfigured") in _alerts(db)


@pytest.mark.parametrize("after_persistence", [False, True])
def test_alert_failure_keeps_window_retryable(tmp_path, monkeypatch, after_persistence):
    db, engine = _engine(tmp_path)
    window = _w("P1", 1, dup=1)
    ingest_window(db, window)
    original_alert = engine._alert

    def interrupted(*args):
        if after_persistence:
            original_alert(*args)
        raise RuntimeError("injected interruption")

    with monkeypatch.context() as context:
        context.setattr(engine, "_alert", interrupted)
        with pytest.raises(RuntimeError, match="injected interruption"):
            engine.tick()
    with db.session() as session:
        assert session.get(MetricWindowRow, window.event_id).processed is False
    engine.tick()
    engine.tick()
    assert len(_alerts(db)) == 1
    with db.session() as session:
        assert session.get(WaveRow, "W").status == "Suspended"
        assert session.get(MetricWindowRow, window.event_id).processed is True


def test_old_alert_cannot_offer_or_record_rollback_after_finality(tmp_path):
    db, engine = _engine(tmp_path)
    ingest_window(db, _w("P1", 1, dup=1))
    engine.tick()
    engine.tick(now=utcnow() + timedelta(seconds=61))
    with db.session() as session:
        alert = session.query(AlertRow).filter_by(rule_id="MON-INT-01").one()
        alert_id = alert.alert_id
        assert {option["option"]: option["available"] for option in alert.recommendation["options"]}["Rollback"] is False
    actor = Principal("auditor", "Auditor", {"Federation.CAB"})
    with pytest.raises(ValueError, match="option not available"):
        record_monitor_decision(db, alert_id, actor, "Rollback", "stale browser page")


def test_monitor_decision_requires_reason_and_open_alert(tmp_path):
    db, engine = _engine(tmp_path)
    ingest_window(db, _w("P1", 1, dup=1))
    engine.tick()
    with db.session() as session:
        alert_id = session.query(AlertRow).one().alert_id
    actor = Principal("auditor", "Auditor", {"Federation.CAB"})
    with pytest.raises(ValueError, match="reason"):
        record_monitor_decision(db, alert_id, actor, "Hold", "  ")
    record_monitor_decision(db, alert_id, actor, "Hold", "review required")
    with pytest.raises(ValueError, match="already decided"):
        record_monitor_decision(db, alert_id, actor, "Hold", "duplicate")


def test_staleness_becomes_unknown(tmp_path):
    db, eng = _engine(tmp_path)
    ingest_window(db, _w("P1", 1))
    ingest_window(db, _w("P2", 1))
    eng.tick()
    eng.tick(now=utcnow() + timedelta(seconds=16))
    assert {("MON-FRESH-01", "P1"), ("MON-FRESH-01", "P2")} <= {(a[0], a[1]) for a in _alerts(db)}


def test_alert_persists_when_llm_fails(tmp_path):
    def boom(_):
        raise RuntimeError("model down")

    db, eng = _engine(tmp_path, explainer=boom)
    ingest_window(db, _w("P1", 1, dup=1))
    eng.tick()
    import time

    time.sleep(0.5)
    assert _alerts(db)[0][3] == "Unavailable"


def test_irreversible_point_removes_plain_rollback():
    before = {o["option"]: o["available"] for o in options_for("Hold", False)}
    after = {o["option"]: o["available"] for o in options_for("Hold", True)}
    assert before["Rollback"] is True and after["Rollback"] is False
    assert all(not o["executable_by_product"] for o in options_for("Hold", True))
    assert {o["option"]: o["available"] for o in options_for("Unknown", False)}["Continue"] is False


@pytest.mark.parametrize("frozen", [None, "f" * 64])
def test_cutover_never_starts_without_the_cab_approved_rollback_criteria(tmp_path, frozen):
    from factory.db import SnapshotRow

    db, eng = _engine(tmp_path)
    with db.session() as s:
        snap = s.get(SnapshotRow, "snap-w")
        criteria = dict(snap.payload["rollback_criteria"])
        snap.payload = {**snap.payload, "rollback_criteria": {**criteria, "sha256": frozen} if frozen else None}
    eng.tick()
    eng.tick()
    alerts = [a for a in _alerts(db) if a[0] == "MON-CRIT-01"]
    assert alerts == [("MON-CRIT-01", "wave:W", "Unknown", "NotConfigured")]
    with db.session() as s:
        assert s.get(WaveRow, "W").status == "Suspended"
        alert = s.query(AlertRow).filter_by(rule_id="MON-CRIT-01").one()
        assert {o["option"] for o in alert.recommendation["options"] if o["available"]} == {"HoldUntilCriteriaReapproved"}
    cab = Principal("cab", "CAB", {"Federation.CAB"})
    with pytest.raises(ValueError):
        record_monitor_decision(db, alert.alert_id, cab, "Continue", "ignore")
    record_monitor_decision(db, alert.alert_id, cab, "HoldUntilCriteriaReapproved", "criteria differ from the approved ones")
    eng.tick()
    assert len([a for a in _alerts(db) if a[0] == "MON-CRIT-01"]) == 1  # one alert per snapshot, not one per tick


def test_matching_rollback_criteria_start_the_cutover(tmp_path):
    db, eng = _engine(tmp_path)
    eng.tick()
    assert not [a for a in _alerts(db) if a[0] == "MON-CRIT-01"]
    with db.session() as s:
        assert s.get(WaveRow, "W").status == "InCutover"
