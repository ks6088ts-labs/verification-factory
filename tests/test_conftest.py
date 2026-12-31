from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import func, select

from conftest import env as env_fixture
from factory.auth import Principal
from factory.contracts import RunRequest
from factory.db import Run, SnapshotRow
from factory.orchestrator import create_run
from factory.runtime import bank_db, fed_db
from factory.web.fed_app import federation_service


@pytest.mark.parametrize("use_template", [False, True])
def test_env_isolates_relational_state(tmp_path, monkeypatch, use_template):
    if use_template:
        monkeypatch.setenv("DATABASE_URL_TEMPLATE", f"sqlite:///{tmp_path}/{{scope}}.db")
    else:
        monkeypatch.delenv("DATABASE_URL_TEMPLATE", raising=False)

    isolated_env = contextmanager(env_fixture.__wrapped__)
    for _ in range(2):
        with isolated_env():
            for bank in ("bank-a", "bank-b"):
                database = bank_db(bank)
                with database.session() as session:
                    assert session.scalar(select(func.count()).select_from(Run)) == 0
                _, created = create_run(database, bank, RunRequest(ai_mode="baseline", idempotency_key="isolation"), "requester", "Requester")
                assert created
            with fed_db().session() as session:
                assert session.scalar(select(func.count()).select_from(SnapshotRow)) == 0
            snapshot = federation_service().create_snapshot(Principal("requester", "Requester", {"Federation.PMO"}))
            assert snapshot.version == 1
