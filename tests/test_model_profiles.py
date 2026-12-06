"""Explicit per-task profile selection must not change defaults or leak credentials."""
import copy
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import factory

REPO = "ghifiardi/tantular-distillation"
PROFILES = {
    "claude": {"provider": "claude-subscription"},
    "glm-5.4": {"provider": "zai-coding", "model": "glm-5.4"},
    "glm-5.3-flash": {"provider": "zai-coding", "model": "glm-5.3-flash"},
}


def config_file(tmp_path, edit=None):
    cfg = copy.deepcopy(factory.load_config())
    cfg["inference"]["profiles"] = copy.deepcopy(PROFILES)
    cfg["repos"]["settings"][REPO]["inference_profiles"] = list(PROFILES)
    if edit:
        edit(cfg)
    path = tmp_path / "factory.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return str(path)


def gate(config, profile, repo=REPO):
    return factory.main(["--config", config, "check-inference", "--repo", repo, "--profile", profile])


def render(config, stage, profile, capsys):
    result = factory.main(["--config", config, "render", "--workflow", stage,
                           "--var", "repo=" + REPO, "--var", "issue_number=1",
                           "--var", "base_branch=main", "--var", "inference_profile=" + profile])
    assert result == 0
    text = capsys.readouterr().out
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line and "<<" not in line)
    return values, text


def test_profiles_validate(tmp_path):
    assert factory.main(["--config", config_file(tmp_path), "validate"]) == 0


@pytest.mark.parametrize("profile", ["glm-5.4", "glm-5.3-flash"])
@pytest.mark.parametrize("stage", ["triage", "implement"])
def test_glm_profile_renders_exact_model_and_official_endpoint(tmp_path, capsys, monkeypatch, profile, stage):
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    values, _ = render(config_file(tmp_path), stage, profile, capsys)
    assert values["provider"] == "zai-coding"
    assert values["model"] == ("glm-5.4[1m]" if profile == "glm-5.4" else profile)
    assert values["gateway_url"] == "https://api.z.ai/api/anthropic"


def test_claude_profile_keeps_subscription_and_stage_model(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    values, _ = render(config_file(tmp_path), "implement", "claude", capsys)
    assert values["provider"] == "claude-subscription"
    assert values["model"] == factory.load_config()["defaults"]["model"]
    assert values["gateway_url"] == ""


def test_missing_zai_never_falls_back_to_claude(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTORY_HAS_CLAUDE_CODE_OAUTH_TOKEN", "true")
    monkeypatch.setenv("FACTORY_HAS_ZAI_API_KEY", "false")
    config = config_file(tmp_path)
    assert gate(config, "glm-5.4") == 1
    assert "ZAI_API_KEY" in capsys.readouterr().out
    assert gate(config, "claude") == 0


def test_zai_profile_needs_only_its_model_credential(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTORY_HAS_CLAUDE_CODE_OAUTH_TOKEN", "false")
    monkeypatch.setenv("FACTORY_HAS_ZAI_API_KEY", "true")
    assert gate(config_file(tmp_path), "glm-5.3-flash") == 0


@pytest.mark.parametrize("profile", ["unknown", "invalid-conflicting-labels", "../glm-5.4"])
def test_unknown_or_conflicting_profile_fails_closed(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("FACTORY_HAS_ZAI_API_KEY", "true")
    assert gate(config_file(tmp_path), profile) == 1


def test_profile_is_scoped_to_registered_repository(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTORY_HAS_ZAI_API_KEY", "true")
    assert gate(config_file(tmp_path), "glm-5.4", repo="ghifiardi/tantular-cyber") == 1


def test_default_provider_remains_claude_for_existing_repositories(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTORY_HAS_CLAUDE_CODE_OAUTH_TOKEN", "true")
    assert factory.main(["--config", config_file(tmp_path), "check-inference"]) == 0
    assert "claude-subscription" in capsys.readouterr().out


@pytest.mark.parametrize("profile", [
    {"provider": "unknown"},
    {"provider": "zai-coding"},
    {"provider": "zai-coding", "model": "glm-unknown"},
    {"provider": "zai-coding", "model": "glm-5.4", "url": "https://elsewhere.example"},
])
def test_invalid_profiles_rejected(tmp_path, profile):
    path = config_file(tmp_path, lambda cfg: cfg["inference"]["profiles"].update({"bad": profile}))
    assert factory.main(["--config", path, "validate"]) == 1


def test_dangling_repo_profile_rejected(tmp_path):
    path = config_file(tmp_path, lambda cfg: cfg["repos"]["settings"][REPO]["inference_profiles"].append("absent"))
    assert factory.main(["--config", path, "validate"]) == 1
