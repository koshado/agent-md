import json
import sys

import pytest

sys.path.insert(0, "shared/hooks")
import handover_guard as hg

REPLIED = "2026-12-09T06:00:00.000Z"
NOTICE = "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>"


@pytest.fixture
def submit(tmp_path):
    def send(prompt, hours=2, tokens=299000, state=tmp_path / "state"):
        log = tmp_path / ("%d.jsonl" % tokens)
        log.write_text(json.dumps({
            "type": "assistant", "isSidechain": False, "timestamp": REPLIED,
            "message": {"content": [{"type": "text", "text": "ok"}], "usage": {
                "input_tokens": 1000, "cache_read_input_tokens": tokens, "cache_creation_input_tokens": 0}}}) + "\n")
        payload = {"hook_event_name": "UserPromptSubmit", "transcript_path": str(log), "prompt": prompt}
        return hg.evaluate(payload, now=hg.parse_epoch(REPLIED) + hours * 3600, state_dir=str(state))
    return send


def test_every_notice_is_blocked(submit):
    assert [submit(NOTICE).get("decision") for _ in range(3)] == ["block"] * 3


def test_reason_names_the_job_the_hours_and_the_size(submit):
    reason = submit(NOTICE)["reason"]
    assert "background job" in reason.lower() and "2.0 h" in reason and "300K" in reason


def test_a_notice_does_not_use_up_the_users_warning(submit):
    submit(NOTICE)
    assert submit("continue").get("decision") == "block"
    assert submit("continue") == {}


def test_a_notice_in_between_does_not_reset_the_users_warning(submit):
    submit("continue")
    assert submit(NOTICE).get("decision") == "block"
    assert submit("continue") == {}


def test_notice_after_the_user_was_warned_is_blocked(submit):
    submit("continue")
    assert [submit(NOTICE).get("decision") for _ in range(2)] == ["block"] * 2


def test_notice_is_blocked_when_no_state_can_be_saved(submit, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    assert submit(NOTICE, state=blocker).get("decision") == "block"


def test_notice_passes_in_a_small_or_active_session(submit):
    assert submit(NOTICE, tokens=140000) == {}
    assert submit(NOTICE, hours=0.8) == {}


def test_a_message_that_mentions_the_tag_is_the_users(submit):
    text = "what does <task-notification> mean?"
    assert submit(text).get("decision") == "block"
    assert submit(text) == {}


def test_missing_prompt_does_not_crash(submit):
    assert submit(None).get("decision") == "block"
