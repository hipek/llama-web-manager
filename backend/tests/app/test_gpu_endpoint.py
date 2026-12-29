from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from backend.app.main import app


@pytest.fixture
def client(mock_manager, mock_config):
    with patch("backend.app.state.manager", mock_manager), \
         patch("backend.app.state.config", mock_config):
        yield TestClient(app)


class TestGpuStatsEndpoint:
    def test_gpu_stats_returns_list(self, client):
        """GET /gpu-stats should return the GPU stats list."""
        with patch(
            "backend.app.endpoints.gpu.get_gpu_stats",
            return_value=[
                {
                    "vram_total": 8589934592,
                    "vram_used": 4294967296,
                    "vram_used_pct": 50.0,
                    "gpu_busy_pct": 45,
                    "mem_busy_pct": 50,
                }
            ],
        ):
            resp = client.get("/gpu-stats")
            assert resp.status_code == 200
            data = resp.json()
            assert isinstance(data, list)
            assert len(data) == 1
            assert data[0]["vram_total"] == 8589934592
            assert data[0]["vram_used"] == 4294967296

    def test_gpu_stats_empty(self, client):
        """GET /gpu-stats returns empty list when no GPUs."""
        with patch("backend.app.endpoints.gpu.get_gpu_stats", return_value=[]):
            resp = client.get("/gpu-stats")
            assert resp.status_code == 200
            assert resp.json() == []
