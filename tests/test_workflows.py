from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def read_workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def assert_release_gates(workflow: str) -> None:
    expected_commands = [
        "uv run ruff check .",
        "uv run ruff format --check .",
        "uv run pytest",
        "bun run test:web",
        "bun run lint",
        "bun run typecheck",
        "bun run web:api-types",
        "git diff --exit-code -- webapp/src/api-types.generated.ts",
        "bun run web:build",
        "git diff --exit-code -- src/pbi_agent/web/static/app",
        "bun run docs:build",
    ]

    for command in expected_commands:
        assert command in workflow


def test_tests_workflow_runs_local_release_validation_gates() -> None:
    assert_release_gates(read_workflow("tests.yml"))


def test_release_workflow_runs_validation_gates_and_changelog_notes() -> None:
    workflow = read_workflow("release.yml")

    assert 'bun-version: "1.5.0"' in workflow
    assert "bun install --frozen-lockfile" in workflow
    assert_release_gates(workflow)
    assert "docs/changelog/v$VERSION.md" in workflow
    assert "--notes-file" in workflow
    assert "twine upload dist/*" in workflow
    assert 'gh release create "$TAG"' in workflow
    assert 'gh release edit "$TAG" --draft=false --latest' in workflow


def test_release_workflow_fails_when_changelog_notes_are_missing() -> None:
    workflow = read_workflow("release.yml")

    notes_file_index = workflow.index('NOTES_FILE="docs/changelog/v$VERSION.md"')
    missing_check_index = workflow.index('[ ! -f "$NOTES_FILE" ]')
    exit_index = workflow.index("exit 1", missing_check_index)
    upload_index = workflow.index("twine upload dist/*")
    create_index = workflow.index('gh release create "$TAG"')
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')
    notes_arg_index = workflow.index('--notes-file "$NOTES_FILE"', create_index)

    assert notes_file_index < missing_check_index < exit_index < create_index
    assert create_index < upload_index < publish_index
    assert create_index < notes_arg_index
    assert "Release for pbi-agent version $VERSION" not in workflow


@pytest.mark.parametrize("notes_exist", [False, True])
def test_release_workflow_checks_changelog_file(tmp_path, notes_exist) -> None:
    workflow = read_workflow("release.yml")
    notes_step = workflow.split("      - name: Check release notes\n", 1)[1].split(
        "\n      - name:", 1
    )[0]
    script = dedent(notes_step.split("        run: |\n", 1)[1])
    if notes_exist:
        notes = tmp_path / "docs/changelog/v0.31.0.md"
        notes.parent.mkdir(parents=True)
        notes.write_text("# v0.31.0\n", encoding="utf-8")

    result = subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        env={**os.environ, "VERSION": "0.31.0"},
        capture_output=True,
        text=True,
        check=False,
    )

    if notes_exist:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0
        assert "Missing changelog notes: docs/changelog/v0.31.0.md" in result.stderr


def test_release_workflow_rejects_release_target_mismatch_before_publishing() -> None:
    workflow = read_workflow("release.yml")

    release_view_index = workflow.index(
        'gh release view "$TAG" --json targetCommitish --jq .targetCommitish'
    )
    mismatch_index = workflow.index(
        '[ -n "$release_target" ] && [ "$release_target" != "$GITHUB_SHA" ]'
    )
    exit_index = workflow.index("exit 1", mismatch_index)
    create_index = workflow.index('gh release create "$TAG"')
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert release_view_index < mismatch_index < exit_index < create_index
    assert create_index < upload_index < publish_index


def test_release_workflow_rejects_non_current_master_before_side_effects() -> None:
    workflow = read_workflow("release.yml")

    draft_guard_index = workflow.index("Verify current master before release draft")
    fetch_index = workflow.index("git fetch origin master", draft_guard_index)
    rev_parse_index = workflow.index("git rev-parse origin/master", fetch_index)
    mismatch_index = workflow.index(
        '[ "$current_master" != "$GITHUB_SHA" ]', rev_parse_index
    )
    message_index = workflow.index("Refusing to release $GITHUB_SHA", mismatch_index)
    exit_index = workflow.index("exit 1", message_index)
    create_index = workflow.index('gh release create "$TAG"')
    upload_guard_index = workflow.index("Verify current master before PyPI upload")
    upload_index = workflow.index("twine upload dist/*")
    publish_guard_index = workflow.index(
        "Verify current master before GitHub release publish"
    )
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert fetch_index < rev_parse_index < mismatch_index < message_index < exit_index
    assert exit_index < create_index < upload_guard_index < upload_index
    assert upload_index < publish_guard_index < publish_index
    assert workflow.count("git fetch origin master") == 3
    assert workflow.count("git rev-parse origin/master") == 3


def test_release_workflow_rejects_existing_tag_before_publishing() -> None:
    workflow = read_workflow("release.yml")

    tag_check_index = workflow.index('git ls-remote --tags origin "refs/tags/$TAG"')
    existing_tag_index = workflow.index('[ -n "$tag_ref" ] && [ -z "$release_target" ]')
    exit_index = workflow.index("exit 1", existing_tag_index)
    create_index = workflow.index('gh release create "$TAG"')
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert tag_check_index < existing_tag_index < exit_index < create_index
    assert create_index < upload_index < publish_index
    assert "without a matching GitHub release" in workflow


def test_release_workflow_rejects_existing_pypi_without_matching_draft() -> None:
    workflow = read_workflow("release.yml")

    pypi_check_index = workflow.index("https://pypi.org/pypi/{}/{}/json")
    complete_status_index = workflow.index('[ "$pypi_status" = "complete" ]')
    pypi_collision_index = workflow.index("without a matching draft release")
    create_index = workflow.index('gh release create "$TAG"')
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert "urllib.request" in workflow
    assert (
        pypi_check_index < complete_status_index < pypi_collision_index < create_index
    )
    assert create_index < upload_index < publish_index


def test_release_workflow_requires_complete_pypi_artifacts_before_publish() -> None:
    workflow = read_workflow("release.yml")

    pypi_check_index = workflow.index("https://pypi.org/pypi/{}/{}/json")
    filenames_index = workflow.index('item.get("filename", "")')
    wheel_index = workflow.index('filename.endswith(".whl")')
    sdist_index = workflow.index('filename.endswith(".tar.gz")')
    partial_status_index = workflow.index('print("partial")')
    partial_guard_index = workflow.index('[ "$pypi_status" = "partial" ]')
    partial_message_index = workflow.index("has incomplete artifacts")
    partial_exit_index = workflow.index("exit 1", partial_message_index)
    pypi_recovery_index = workflow.index(
        'echo "PyPI version $VERSION already exists; publishing existing draft release."'
    )
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert pypi_check_index < filenames_index < wheel_index < sdist_index
    assert sdist_index < partial_status_index < partial_guard_index
    assert partial_guard_index < partial_message_index < partial_exit_index
    assert partial_exit_index < pypi_recovery_index < upload_index < publish_index


def test_release_workflow_skips_when_package_version_did_not_change() -> None:
    workflow = read_workflow("release.yml")

    fetch_depth_index = workflow.index("fetch-depth: 0")
    before_index = workflow.index("BEFORE_SHA: ${{ github.event.before }}")
    previous_version_index = workflow.index("previous_version = tomllib.loads")
    should_release_index = workflow.index(
        "should_release = previous_version != version"
    )
    skip_index = workflow.index("Package version did not change; skipping release.")
    guard_index = workflow.index(
        "if: ${{ steps.version.outputs.should_release == 'true' }}"
    )
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert fetch_depth_index < before_index < previous_version_index
    assert previous_version_index < should_release_index < skip_index
    assert skip_index < guard_index < upload_index < publish_index


def test_release_workflow_supports_serialized_manual_retries() -> None:
    workflow = read_workflow("release.yml")

    assert "workflow_dispatch:\n    inputs:\n      version:" in workflow
    assert "required: true\n        type: string" in workflow
    assert "REQUESTED_VERSION: ${{ inputs.version }}" in workflow
    assert "concurrency:\n  group: release\n  cancel-in-progress: false" in workflow


@pytest.mark.parametrize(
    ("ref", "requested_version", "expected_error"),
    [
        ("refs/heads/master", "0.31.0", None),
        ("refs/heads/master", "0.30.0", "does not match package version"),
        ("refs/heads/master", "", "does not match package version"),
        ("refs/heads/release-fix", "0.31.0", "must run from master"),
        ("refs/tags/v0.31.0", "0.31.0", "must run from master"),
    ],
)
def test_release_workflow_manual_retry_requires_master_and_matching_version(
    tmp_path, ref, requested_version, expected_error
) -> None:
    workflow = read_workflow("release.yml")
    version_step = workflow.split("      - name: Read package version\n", 1)[1]
    script = dedent(
        version_step.split("          python - <<'PY'\n", 1)[1].split(
            "          PY\n", 1
        )[0]
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "pbi-agent"\nversion = "0.31.0"\n',
        encoding="utf-8",
    )
    output = tmp_path / "github-output"

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "BEFORE_SHA": "",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": ref,
            "REQUESTED_VERSION": requested_version,
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        check=False,
    )

    if expected_error is not None:
        assert result.returncode != 0
        assert expected_error in result.stderr
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert output.read_text(encoding="utf-8") == (
            "project_name=pbi-agent\nversion=0.31.0\ntag=v0.31.0\nshould_release=true\n"
        )


def test_release_workflow_rebuilds_static_assets_before_distribution() -> None:
    workflow = read_workflow("release.yml")

    build_index = workflow.index("bun run web:build")
    diff_index = workflow.index("git diff --exit-code -- src/pbi_agent/web/static/app")
    distribution_index = workflow.index("python -m build")

    assert 'bun-version: "1.5.0"' in workflow
    assert "bun install --frozen-lockfile" in workflow
    assert build_index < diff_index < distribution_index


def test_release_workflow_creates_draft_before_pypi_then_publishes_release() -> None:
    workflow = read_workflow("release.yml")

    build_index = workflow.index("python -m build")
    create_index = workflow.index('gh release create "$TAG"')
    upload_index = workflow.index("twine upload dist/*")
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert build_index < create_index < upload_index < publish_index


def test_release_workflow_reuses_draft_for_partial_release_recovery() -> None:
    workflow = read_workflow("release.yml")

    draft_check_index = workflow.index(
        'gh release view "$TAG" --json isDraft --jq .isDraft'
    )
    reuse_index = workflow.index("Reusing draft release $TAG for $GITHUB_SHA.")
    refresh_notes_index = workflow.index(
        'gh release edit "$TAG" --notes-file "$NOTES_FILE"', reuse_index
    )
    create_index = workflow.index('gh release create "$TAG"')
    pypi_recovery_index = workflow.index(
        'echo "PyPI version $VERSION already exists; publishing existing draft release."'
    )
    skip_upload_index = workflow.index(
        'echo "upload_pypi=false" >> "$GITHUB_OUTPUT"', pypi_recovery_index
    )
    upload_guard_index = workflow.index(
        "steps.draft_release.outputs.upload_pypi == 'true'"
    )
    publish_guard_index = workflow.index(
        "steps.draft_release.outputs.publish_release == 'true'"
    )
    publish_index = workflow.index('gh release edit "$TAG" --draft=false --latest')

    assert draft_check_index < reuse_index < refresh_notes_index < create_index
    assert create_index < pypi_recovery_index < skip_upload_index
    assert skip_upload_index < upload_guard_index < publish_guard_index < publish_index


def test_release_workflow_does_not_skip_existing_pypi_artifacts() -> None:
    workflow = read_workflow("release.yml")

    upload_index = workflow.index("twine upload dist/*")
    assert "--skip-existing" not in workflow
    assert workflow.index("python -m build") < upload_index


def test_publish_workflow_is_not_a_downstream_release_side_effect() -> None:
    assert not (WORKFLOWS / "publish.yml").exists()


def test_docs_deploy_workflow_pins_bun_version() -> None:
    workflow = read_workflow("deploy-docs.yml")

    assert 'bun-version: "1.5.0"' in workflow


def test_site_workflow_deploys_only_from_master() -> None:
    build, deploy = read_workflow("deploy-site.yml").split("\n  deploy:\n", 1)

    assert 'bun-version: "1.5.0"' in build
    assert "bunx cf deploy dist --dry-run" in build
    assert "secrets." not in build
    assert "if: github.ref == 'refs/heads/master'" in deploy
    assert "name: pbi-agent.com" in deploy
    assert "bunx cf deploy dist --message" in deploy
