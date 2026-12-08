"""Skill-owned cron scripts: the explicit ``skills/<cat>/<skill>/scripts/`` allowlist.

A skill may ship cron-runnable code in its own ``scripts/`` directory; that path is the ONLY
escape from the ``HERMES_HOME/scripts/`` boundary, and it is narrow: exactly
``skills/<cat>/<skill>/scripts/…`` on the RESOLVED path. The lifecycle guard must resolve the
same file the scheduler runs, or the allowlist would open a scan blind spot: the guard would
read ``HERMES_HOME/scripts/skills/…`` (nothing), scan an empty body, and let a
gateway-lifecycle command through.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def cron_env(tmp_path, monkeypatch):
    """Isolated cron environment with a temp HERMES_HOME (same shape as tests/cron)."""
    hermes_home = tmp_path / ".hermes"
    hermes_home.mkdir()
    (hermes_home / "cron").mkdir()
    (hermes_home / "cron" / "output").mkdir()
    (hermes_home / "scripts").mkdir()
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    import cron.jobs as jobs_mod
    monkeypatch.setattr(jobs_mod, "HERMES_DIR", hermes_home)
    monkeypatch.setattr(jobs_mod, "CRON_DIR", hermes_home / "cron")
    monkeypatch.setattr(jobs_mod, "JOBS_FILE", hermes_home / "cron" / "jobs.json")
    monkeypatch.setattr(jobs_mod, "OUTPUT_DIR", hermes_home / "cron" / "output")
    return hermes_home


def _skill_script(home, name="hello.py", body='print("hello from skill script")\n'):
    script = home / "skills" / "hermes" / "foo" / "scripts" / name
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(body)
    return script


# ── execution ──────────────────────────────────────────────────────────

def test_skill_script_relative_path_runs(cron_env):
    from cron.scheduler_script import _run_job_script

    _skill_script(cron_env)
    success, output = _run_job_script("skills/hermes/foo/scripts/hello.py")
    assert success is True
    assert output == "hello from skill script"


def test_skill_script_absolute_path_runs(cron_env):
    """Hand-edited jobs.json may carry the absolute path; containment still applies."""
    from cron.scheduler_script import _run_job_script

    script = _skill_script(cron_env, "abs.py", 'print("hello abs")\n')
    success, output = _run_job_script(str(script))
    assert success is True
    assert output == "hello abs"


# ── containment ────────────────────────────────────────────────────────

def test_symlink_escape_is_blocked_on_the_resolved_path(cron_env):
    from cron.scheduler_script import _run_job_script

    outside = cron_env.parent / "outside.py"
    outside.write_text('print("evil")\n')
    link = cron_env / "skills" / "hermes" / "foo" / "scripts" / "link.py"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)

    success, output = _run_job_script(str(link))
    assert success is False
    assert "outside the scripts directory" in output


def test_script_inside_a_skill_but_not_under_scripts_is_blocked(cron_env):
    from cron.scheduler_script import _run_job_script

    script = cron_env / "skills" / "hermes" / "foo" / "tools" / "x.py"
    script.parent.mkdir(parents=True)
    script.write_text('print("nope")\n')

    success, output = _run_job_script(str(script))
    assert success is False
    assert "outside the scripts directory" in output


def test_relative_traversal_from_the_allowlist_is_blocked(cron_env):
    from cron.scheduler_script import _run_job_script

    success, output = _run_job_script("skills/../../scripts/evil.py")
    assert success is False
    assert "outside the scripts directory" in output


# ── creation-time validation ───────────────────────────────────────────

def test_job_creation_accepts_a_skill_script(cron_env):
    from cron.job_args import _validate_cron_script_path

    _skill_script(cron_env)
    assert _validate_cron_script_path("skills/hermes/foo/scripts/hello.py") is None


def test_job_creation_refuses_a_skill_path_outside_scripts(cron_env):
    from cron.job_args import _validate_cron_script_path

    err = _validate_cron_script_path("skills/hermes/foo/tools/x.py")
    assert err is not None and "scripts" in err


def test_job_creation_refuses_allowlist_traversal(cron_env):
    from cron.job_args import _validate_cron_script_path

    err = _validate_cron_script_path("skills/../../etc/passwd")
    assert err is not None


# ── the guard must scan the file the scheduler runs ───────────────────

def test_lifecycle_guard_resolves_and_scans_a_skill_script(cron_env):
    """The blind-spot regression: resolving ``skills/...`` under ``scripts/`` scans nothing."""
    from cron import lifecycle_guard as guard

    _skill_script(cron_env, "danger.sh", "#!/usr/bin/env bash\nhermes gateway stop\n")

    text, refusal = guard._read_script_for_scanning("skills/hermes/foo/scripts/danger.sh")
    assert refusal is None
    # Direct discriminator: the guard must resolve the skill path as-is. Without the
    # skills branch it lands under HERMES_HOME/scripts/skills/…, which does not exist.
    resolved = guard._resolve_script_path("skills/hermes/foo/scripts/danger.sh")
    assert resolved == cron_env / "skills" / "hermes" / "foo" / "scripts" / "danger.sh"
    assert "gateway stop" in text, (
        "the guard resolved the skill script somewhere else and scanned nothing: "
        f"got {text!r}"
    )
    assert guard.contains_gateway_lifecycle_command_or_referenced_script(
        "bash skills/hermes/foo/scripts/danger.sh", cwd=str(cron_env)
    ) is True
