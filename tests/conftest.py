"""Explicit temporary authorization for tests of an enabled automatic workflow."""
import json
import pytest


@pytest.fixture
def automatic_approval_enabled(tmp_path):
    path = tmp_path / 'config/automatic_approval.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'status': 'enabled', 'human_decision': {
        'by': 'human:test-reviewer', 'evidence': 'Synthetic test fixture; no real approval authorization'}}))
    return tmp_path
