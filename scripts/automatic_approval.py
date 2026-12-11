"""Fail-closed automatic-approval state, shared by execution and recovery."""
import json
from pathlib import Path


def require_enabled(root):
    path = Path(root) / 'config/automatic_approval.json'
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ValueError('Automatic approval paused: approval state is missing or unreadable') from exc
    decision = state.get('human_decision') if isinstance(state, dict) else None
    if (not isinstance(state, dict) or state.get('status') != 'enabled'
            or not isinstance(decision, dict)
            or not str(decision.get('by', '')).startswith('human:')
            or not str(decision.get('evidence', '')).strip()):
        raise ValueError('Automatic approval paused: explicit recorded human resumption is required')
