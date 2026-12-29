from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml
from starlette.testclient import TestClient

from backend.app import state
from backend.app.main import app
from backend.config.loader import ServerConfig
from backend.modules.server_manager import ServerManager


@pytest.fixture
def mock_config(tmp_path: Path):
    config = MagicMock()
    config.server_port = 11434
    config.server_host = "0.0.0.0"
    config.models_dir = str(tmp_path / "models")
    config.log_lines = 10
    config.log_path = str(tmp_path / "logs" / "llama-server.log")
    (tmp_path / "models").mkdir(exist_ok=True)
    return config


@pytest.fixture
def client(mock_config, tmp_path):
    # Create a real ServerManager instance
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "llama_server_path: /usr/bin/llama-server\n"
        "models_dir: /tmp/models\n"
        "server_port: 11434\n"
        "llamacpp_params:\n"
        "  custom_params:\n"
        "    flash-attn: 'on'\n"
    )
    config = ServerConfig(
        llama_server_path="/usr/bin/llama-server",
        models_dir=str(tmp_path / "models"),
        server_port=11434,
        server_host="0.0.0.0",
        web_port=9000,
        log_lines=10,
        context_size=8000,
        threads=4,
        top_p=0.9,
        top_k=10,
        min_p=0.05,
        embeddings=True,
        jinja=True,
    )
    manager = ServerManager(config)
    with patch.object(state, "manager", manager), \
         patch.object(state, "config", mock_config), \
         patch.object(state, "config_path", config_path):
        yield manager, TestClient(app)


class TestGpuStatsEndpoint:
    def test_gpu_stats_returns_list(self, client):
        """GET /gpu-stats should return the GPU stats list."""
        manager, test_client = client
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
            resp = test_client.get("/gpu-stats")
            assert resp.status_code == 200
            data = resp.json()
            assert isinstance(data, list)
            assert len(data) == 1
            assert data[0]["vram_total"] == 8589934592
            assert data[0]["vram_used"] == 4294967296

    def test_gpu_stats_empty(self, client):
        """GET /gpu-stats returns empty list when no GPUs."""
        manager, test_client = client
        with patch("backend.app.endpoints.gpu.get_gpu_stats", return_value=[]):
            resp = test_client.get("/gpu-stats")
            assert resp.status_code == 200
            assert resp.json() == []


class TestStatusReadyFlag:
    def test_status_includes_ready_flag_true(self, client, tmp_path: Path):
        """Status should include ready=True when manager reports ready."""
        manager, test_client = client
        log_path = tmp_path / "llama-server.log"
        log_path.write_text("Loading model...\nmodel loaded\nDone.\n")
        manager._log_path = str(log_path)
        # Simulate running with ready state
        manager._process = MagicMock()
        manager._process.poll.return_value = None
        manager._ready = True
        resp = test_client.get("/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ready"] is True

    def test_status_ready_flag_false(self, client, tmp_path: Path):
        """Status should include ready=False when not ready."""
        manager, test_client = client
        log_path = tmp_path / "llama-server.log"
        log_path.write_text("Loading model...\nProcessing tokens\n")
        manager._log_path = str(log_path)
        # Simulate not ready
        manager._ready = False
        resp = test_client.get("/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ready"] is False


class TestRestartNoModel:
    def test_restart_with_no_model_loaded(self, client, tmp_path: Path):
        """Restart should work even when no model was ever loaded."""
        manager, test_client = client
        config_path = tmp_path / "config.yaml"
        config_path.write_text("llama_server_path: /usr/bin/llama-server\nmodels_dir: /tmp/models\nserver_port: 11434\n")
        # Ensure no model was loaded
        manager._current_model = None
        with patch("backend.modules.server_manager.subprocess.Popen") as mock_popen:
            mock_popen.return_value = MagicMock()
            resp = test_client.post("/restart")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "restarting"

    def test_restart_with_model_loaded(self, client, tmp_path: Path):
        """Restart should work when a model was previously loaded."""
        manager, test_client = client
        config_path = tmp_path / "config.yaml"
        config_path.write_text("llama_server_path: /usr/bin/llama-server\nmodels_dir: /tmp/models\nserver_port: 11434\n")
        manager._current_model = "/models/test.gguf"
        with patch("backend.modules.server_manager.subprocess.Popen") as mock_popen:
            mock_popen.return_value = MagicMock()
            resp = test_client.post("/restart")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "restarting"


class TestCheckStartupFailure:
    def test_startup_failure_captures_error(self, client, tmp_path: Path):
        """_check_startup_failure should capture error when process exits."""
        manager, test_client = client
        log_path = tmp_path / "llama-server.log"
        log_path.write_text("Error: cannot open model file\n")
        manager._log_path = str(log_path)
        # Create a mock process that returns exit code 1
        mock_process = MagicMock()
        mock_process.poll.return_value = 1
        manager._process = mock_process
        manager._check_startup_failure()
        assert manager._last_error is not None
        assert "exited with code 1" in manager._last_error

    def test_startup_success_no_error(self, client, tmp_path: Path):
        """_check_startup_failure should not set error when process is running."""
        manager, test_client = client
        log_path = tmp_path / "llama-server.log"
        log_path.write_text("model loaded\n")
        manager._log_path = str(log_path)
        # Create a mock process that returns None (still running)
        mock_process = MagicMock()
        mock_process.poll.return_value = None
        manager._process = mock_process
        manager._check_startup_failure()
        assert manager._last_error is None

    def test_startup_failure_with_log_lines(self, client, tmp_path: Path):
        """_check_startup_failure should include log lines in error message."""
        manager, test_client = client
        log_path = tmp_path / "llama-server.log"
        log_path.write_text("Error: cannot open model file\nAnother error\n")
        manager._log_path = str(log_path)
        mock_process = MagicMock()
        mock_process.poll.return_value = 2
        manager._process = mock_process
        manager._check_startup_failure()
        assert "exited with code 2" in manager._last_error
        assert "cannot open model file" in manager._last_error

    def test_startup_failure_no_log_lines(self, client, tmp_path: Path):
        """_check_startup_failure should handle missing log file."""
        manager, test_client = client
        # Log path doesn't exist
        manager._log_path = str(tmp_path / "nonexistent.log")
        mock_process = MagicMock()
        mock_process.poll.return_value = 1
        manager._process = mock_process
        manager._check_startup_failure()
        assert manager._last_error is not None
        assert "exited with code 1" in manager._last_error
