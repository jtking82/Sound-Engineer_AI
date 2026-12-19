from pathlib import Path

from dashboard.settings import Settings, load_settings


def test_defaults_when_nothing_is_set():
    settings = load_settings({})
    assert settings.configured is False
    assert settings.service_type == "Weekend Experience"
    assert settings.port == 8000
    assert settings.cache_path.parts[-2:] == ("data", "service_order_cache.json")


def test_reads_values_from_env():
    settings = load_settings(
        {
            "PCO_APP_ID": "fake-app-id",
            "PCO_SECRET": "fake-secret-value",
            "PCO_SERVICE_TYPE": "Youth Service",
            "DASHBOARD_PORT": "8080",
        }
    )
    assert settings.configured is True
    assert settings.service_type == "Youth Service"
    assert settings.port == 8080


def test_credentials_never_appear_in_repr():
    settings = load_settings({"PCO_APP_ID": "fake-app-id", "PCO_SECRET": "fake-secret-value"})
    text = repr(settings)
    assert "fake-app-id" not in text
    assert "fake-secret-value" not in text


def test_placeholder_values_count_as_not_configured():
    settings = load_settings({"PCO_APP_ID": "your-app-id-here", "PCO_SECRET": "your-secret-here"})
    assert settings.configured is False


def test_bad_port_falls_back_to_default():
    assert load_settings({"DASHBOARD_PORT": "eighty"}).port == 8000


def test_env_example_has_only_placeholders():
    example = (Path(__file__).resolve().parents[1] / ".env.example").read_text()
    assert "PCO_APP_ID=your-app-id-here" in example
    assert "PCO_SECRET=your-secret-here" in example
    settings = Settings(pco_app_id="your-app-id-here", pco_secret="your-secret-here")
    assert settings.configured is False
