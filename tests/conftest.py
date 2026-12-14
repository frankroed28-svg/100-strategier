import pytest

from krypto import config


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    import requests

    def boom(*_a, **_k):
        raise AssertionError("test må ikke kalde netværket")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)
