import pytest


@pytest.fixture(autouse=True)
def private_config_dir(tmp_path_factory, monkeypatch):
    """No test reads or writes the real ~/.config (the channel list lives there)."""
    monkeypatch.setenv("CSAI_CONFIG_DIR", str(tmp_path_factory.mktemp("config")))
