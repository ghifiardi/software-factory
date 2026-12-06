"""Repository-specific positive path scope must combine with existing denials."""
import copy
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import factory

REPO = "ghifiardi/tantular-distillation"


def config_file(tmp_path, allowed=None):
    cfg = copy.deepcopy(factory.load_config())
    cfg["repos"]["allow"].append(REPO)
    cfg["repos"]["settings"][REPO] = {
        "allowed_paths": ["agent_service/node/**", "agent_service/tests/**"] if allowed is None else allowed,
        "protected_paths": ["agent_service/tests/fixtures/**"],
    }
    path = tmp_path / "factory.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return str(path)


def check(path, files, *options):
    return factory.main(["--config", path, "check-paths", "--repo", REPO, "--files", files, *options])


def test_declared_scope_validates_and_accepts_code(tmp_path):
    p = config_file(tmp_path)
    assert factory.main(["--config", p, "validate"]) == 0
    assert check(p, "agent_service/node/main.mjs,agent_service/tests/tasks.test.mjs") == 0


@pytest.mark.parametrize("file", [
    "src/generate.py", "README.md", "new-root/file.py", "agent_service/evidence/record.json",
    "agent_service/node/../../../src/generate.py", "/agent_service/node/main.mjs",
    "agent_service\\node\\main.mjs",
])
def test_outside_or_noncanonical_paths_refused(tmp_path, file):
    assert check(config_file(tmp_path), file) == 1


def test_protection_and_file_count_still_apply(tmp_path):
    p = config_file(tmp_path)
    assert check(p, "agent_service/tests/fixtures/record.json") == 1
    assert check(p, ",".join(f"agent_service/node/{i}.mjs" for i in range(26))) == 1


def test_environment_repo_identity_applies_scope(tmp_path, monkeypatch):
    p = config_file(tmp_path)
    monkeypatch.setenv("REPO", REPO)
    assert factory.main(["--config", p, "check-paths", "--files", "src/other.py"]) == 1


@pytest.mark.parametrize("allowed", [[], "agent_service/**", [""], ["../**"], ["/agent_service/**"], ["agent_service\\**"]])
def test_invalid_positive_scopes_rejected(tmp_path, allowed):
    assert factory.main(["--config", config_file(tmp_path, allowed), "validate"]) == 1


def test_explicit_allow_mode_keeps_its_existing_behavior(tmp_path):
    p = config_file(tmp_path)
    assert check(p, "evals/a.json", "--allow", "evals/**") == 0
    assert check(p, "src/b.py", "--allow", "evals/**") == 1
