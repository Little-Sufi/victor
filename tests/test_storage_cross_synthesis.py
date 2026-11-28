"""Tests for the StorageCrossSynthesis engine."""

import json
from pathlib import Path
from core.gateways.storage_cross_synthesis import StorageCrossSynthesis


def test_storage_cross_synthesis_get_mesh_status(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    # Create dummy artifact
    (vault_dir / "Revenue_Tracker.csv").write_text("2026-11-15,$500,Active\n", encoding="utf-8")

    engine = StorageCrossSynthesis(data_root=data_dir, vault_root=vault_dir)
    status = engine.get_mesh_status()

    assert status["status"] == "synchronized"
    assert status["nvme_storage"]["mounted"] is True
    assert status["workspace_vault"]["total_staged_files"] == 1


def test_storage_cross_synthesis_sync_staged_artifacts(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    (vault_dir / "Revenue_Tracker.csv").write_text("2026-11-15,$500,Active\n", encoding="utf-8")
    (vault_dir / "Plan.md").write_text("# Plan\n", encoding="utf-8")

    engine = StorageCrossSynthesis(data_root=data_dir, vault_root=vault_dir)
    res = engine.sync_staged_artifacts()

    assert res["status"] == "success"
    assert res["manifest"]["synced_count"] == 2
    assert (data_dir / "storage_sync" / "Revenue_Tracker.csv").exists()
    assert (data_dir / "storage_sync" / "Plan.md").exists()
    assert (vault_dir / "storage_sync_manifest.json").exists()
