import unittest
from pathlib import Path

from scripts.check_commit_message import (
    CONTENTS_API_COMMIT_AUTHOR_EMAIL,
    CONTENTS_API_COMMIT_BRANCH,
    CONTENTS_API_COMMIT_EXCEPTIONS,
    GATEWAY_BOT_EMAIL,
    gateway_merge_failure_reason,
    validate,
    validate_subject,
    validate_contents_api_commit,
    validate_lockfile_automation_commit,
)

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA = "a" * 40
MAIN_SHA = "b" * 40
FIRST_PARENT = "c" * 40
SECOND_PARENT = "d" * 40


class GatewayMergeCommitPolicyTests(unittest.TestCase):
    def test_accepts_exact_gateway_identity_and_historical_main_parent(self):
        def is_ancestor(candidate, descendant):
            return descendant == MAIN_SHA and candidate in {
                BASE_SHA,
                SECOND_PARENT,
            }

        self.assertIsNone(
            gateway_merge_failure_reason(
                GATEWAY_BOT_EMAIL,
                [FIRST_PARENT, SECOND_PARENT],
                BASE_SHA,
                main_sha=MAIN_SHA,
                is_ancestor=is_ancestor,
            )
        )

    def test_rejects_lookalike_author(self):
        reason = gateway_merge_failure_reason(
            "mojtaba-repository-automation[bot]@users.noreply.github.com",
            [FIRST_PARENT, SECOND_PARENT],
            BASE_SHA,
            main_sha=MAIN_SHA,
            is_ancestor=lambda _candidate, _descendant: True,
        )
        self.assertEqual(
            "author email is not the allowlisted Gateway App identity",
            reason,
        )

    def test_rejects_missing_second_parent_with_specific_diagnostic(self):
        reason = gateway_merge_failure_reason(
            GATEWAY_BOT_EMAIL,
            [FIRST_PARENT],
            BASE_SHA,
            main_sha=MAIN_SHA,
            is_ancestor=lambda _candidate, _descendant: True,
        )
        self.assertEqual("expected exactly two parents; found 1", reason)

    def test_rejects_second_parent_outside_live_main(self):
        reason = gateway_merge_failure_reason(
            GATEWAY_BOT_EMAIL,
            [FIRST_PARENT, SECOND_PARENT],
            BASE_SHA,
            main_sha=MAIN_SHA,
            is_ancestor=lambda candidate, _descendant: candidate == BASE_SHA,
        )
        self.assertEqual(
            "second parent is not an ancestor of the validated main snapshot",
            reason,
        )

    def test_rejects_captured_base_outside_live_main(self):
        reason = gateway_merge_failure_reason(
            GATEWAY_BOT_EMAIL,
            [FIRST_PARENT, SECOND_PARENT],
            BASE_SHA,
            main_sha=MAIN_SHA,
            is_ancestor=lambda _candidate, _descendant: False,
        )
        self.assertEqual(
            "captured PR base is not an ancestor of the validated main snapshot",
            reason,
        )

    def test_rejects_malformed_parent_sha(self):
        reason = gateway_merge_failure_reason(
            GATEWAY_BOT_EMAIL,
            [FIRST_PARENT, "not-a-full-sha"],
            BASE_SHA,
            main_sha=MAIN_SHA,
            is_ancestor=lambda _candidate, _descendant: True,
        )
        self.assertEqual(
            "one or more parent SHAs are not full lowercase commit SHAs",
            reason,
        )

    def test_gateway_subject_is_exact_and_human_issue_trailer_is_unchanged(self):
        merge_message = "Merge branch 'main' into ci/issue-935"
        self.assertEqual(
            [],
            validate(
                merge_message,
                allow_gateway_merge=True,
                expected_branch="ci/issue-935",
            ),
        )
        self.assertTrue(
            validate(
                merge_message,
                allow_gateway_merge=True,
                expected_branch="ci/issue-936",
            )
        )
        # The two replacement PRs retain valid historical Gateway merges from
        # their superseded source branches; each legacy ref is bound to one exact
        # current PR branch and cannot be reused across migrations.
        self.assertEqual(
            [],
            validate(
                "Merge branch 'main' into ci/issue-935",
                allow_gateway_merge=True,
                expected_branch="ci/issue-1526",
            ),
        )
        self.assertEqual(
            [],
            validate(
                "Merge branch 'main' into feat/issue-1013",
                allow_gateway_merge=True,
                expected_branch="feat/issue-1528",
            ),
        )
        self.assertTrue(
            validate(
                "Merge branch 'main' into feat/issue-1013",
                allow_gateway_merge=True,
                expected_branch="ci/issue-1526",
            )
        )
        self.assertTrue(
            validate(
                "Merge branch 'main' into ci/issue-999",
                allow_gateway_merge=True,
                expected_branch="ci/issue-1526",
            )
        )
        for gateway_message, head_ref in (
            ("Merge branch 'main' into ci/issue-1526\n", "ci/issue-1526"),
            ("Merge branch 'main' into ci/issue-935\n", "ci/issue-1526"),
            ("Merge branch 'main' into feat/issue-1528\n", "feat/issue-1528"),
            ("Merge branch 'main' into feat/issue-1013\n", "feat/issue-1528"),
        ):
            with self.subTest(gateway_message=repr(gateway_message), head_ref=head_ref):
                self.assertEqual(
                    [],
                    validate(
                        gateway_message,
                        allow_gateway_merge=True,
                        expected_branch=head_ref,
                    ),
                )
        self.assertTrue(
            validate(
                "Merge branch 'main' into feat/issue-1013\n\n",
                allow_gateway_merge=True,
                expected_branch="feat/issue-1528",
            )
        )
        self.assertEqual(
            [],
            validate("feat(observability): add metrics\n\nIssue: #1013"),
        )
        self.assertTrue(validate("feat(observability): add metrics"))

    def test_accepts_only_the_exact_firmware_lockfile_automation_commit(self):
        message = (
            "chore(firmware): pin standalone BSP lockfiles"
            "\n\nIssue: #935"
        )
        paths = [
            "crates/helmet-bsp-esp32s3/Cargo.lock",
            "crates/helmet-bsp-rp2040-pico/Cargo.lock",
            "crates/helmet-bsp-stm32h753zi/Cargo.lock",
            "crates/helmet-bsp-stm32wl55jc/Cargo.lock",
        ]
        for message_file_content in (message, message + "\n"):
            with self.subTest(message_file_content=repr(message_file_content)):
                self.assertEqual(
                    [],
                    validate_lockfile_automation_commit(
                        "e04012fd74c7ae146150ce05f42f85d4caccb084",
                        "41898282+github-actions[bot]@users.noreply.github.com",
                        message_file_content,
                        paths,
                    ),
                )

    def test_lockfile_automation_exception_rejects_any_identity_message_or_path_change(self):
        message = (
            "chore(firmware): pin standalone BSP lockfiles"
            "\n\nIssue: #935"
        )
        paths = [
            "crates/helmet-bsp-esp32s3/Cargo.lock",
            "crates/helmet-bsp-rp2040-pico/Cargo.lock",
            "crates/helmet-bsp-stm32h753zi/Cargo.lock",
            "crates/helmet-bsp-stm32wl55jc/Cargo.lock",
        ]
        rejected = (
            ("0000000000000000000000000000000000000000",
             "41898282+github-actions[bot]@users.noreply.github.com", message, paths),
            ("e04012fd74c7ae146150ce05f42f85d4caccb084",
             "other-bot@users.noreply.github.com", message, paths),
            ("e04012fd74c7ae146150ce05f42f85d4caccb084",
             "41898282+github-actions[bot]@users.noreply.github.com",
             message + "\nextra", paths),
            ("e04012fd74c7ae146150ce05f42f85d4caccb084",
             "41898282+github-actions[bot]@users.noreply.github.com",
             message + "\n\n", paths),
            ("e04012fd74c7ae146150ce05f42f85d4caccb084",
             "41898282+github-actions[bot]@users.noreply.github.com",
             message, paths + ["README.md"]),
        )
        for commit_sha, author_email, commit_message, changed_paths in rejected:
            with self.subTest(commit_sha=commit_sha, author_email=author_email):
                self.assertTrue(
                    validate_lockfile_automation_commit(
                        commit_sha, author_email, commit_message, changed_paths
                    )
                )


    def test_accepts_only_the_exact_immutable_contents_api_commits(self):
        for commit_sha, (message, paths) in CONTENTS_API_COMMIT_EXCEPTIONS.items():
            with self.subTest(commit_sha=commit_sha):
                self.assertEqual(
                    [],
                    validate_contents_api_commit(
                        commit_sha,
                        CONTENTS_API_COMMIT_AUTHOR_EMAIL,
                        message,
                        sorted(paths),
                        expected_branch=CONTENTS_API_COMMIT_BRANCH,
                    ),
                )

    def test_contents_api_exception_rejects_any_identity_message_branch_or_path_change(self):
        commit_sha, (message, paths) = next(iter(CONTENTS_API_COMMIT_EXCEPTIONS.items()))
        rejected = (
            ("0" * 40, CONTENTS_API_COMMIT_AUTHOR_EMAIL, message,
             sorted(paths), CONTENTS_API_COMMIT_BRANCH),
            (commit_sha, "other@example.com", message,
             sorted(paths), CONTENTS_API_COMMIT_BRANCH),
            (commit_sha, CONTENTS_API_COMMIT_AUTHOR_EMAIL, "test(plan): altered",
             sorted(paths), CONTENTS_API_COMMIT_BRANCH),
            (commit_sha, CONTENTS_API_COMMIT_AUTHOR_EMAIL, message,
             sorted(paths) + ["README.md"], CONTENTS_API_COMMIT_BRANCH),
            (commit_sha, CONTENTS_API_COMMIT_AUTHOR_EMAIL, message,
             sorted(paths), "fix/issue-999"),
        )
        for sha, author_email, commit_message, changed_paths, branch in rejected:
            with self.subTest(commit_sha=sha, author_email=author_email, branch=branch):
                self.assertTrue(
                    validate_contents_api_commit(
                        sha, author_email, commit_message, changed_paths,
                        expected_branch=branch,
                    )
                )

    def test_workflow_pins_the_only_github_actions_lockfile_exception(self):
        workflow = (
            ROOT / ".github" / "workflows" / "ci-pr.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            'elif [[ "$commit_sha" == "e04012fd74c7ae146150ce05f42f85d4caccb084" '
            '&& "$author_email" == "41898282+github-actions[bot]@users.noreply.github.com" ]]',
            workflow,
        )
        self.assertIn("--allow-lockfile-automation-commit", workflow)
        self.assertIn(
            'elif [[ "$author_email" == "m.arvin@live.com" && ( '
            '"$commit_sha" == "3ea5ef7b779b31fbf1f8fb13c1c33042e2109c98" || '
            '"$commit_sha" == "10f9f74f7e23944885a8c23ff71c67dc408aa2dc" || '
            '"$commit_sha" == "10882ae8174ea79d3e35a094c01317be735ee63c" || '
            '"$commit_sha" == "2549d39d09e88c71e9249829a7bee5eb384bb512" || '
            '"$commit_sha" == "9cb895bab2073adebb16be0c1764967d9ca5427a" || '
            '"$commit_sha" == "3fff2cfa409a09ef01fbf24406bacbd1c8ed89b6" ) ]]',
            workflow,
        )
        self.assertIn("--allow-contents-api-commit", workflow)

    def test_t1_fetches_complete_history_and_reads_raw_parent_headers(self):
        workflow = (
            ROOT / ".github" / "workflows" / "ci-pr.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("git rev-parse --is-shallow-repository", workflow)
        self.assertIn(
            "git fetch --unshallow --no-tags origin "
            "+refs/heads/main:refs/remotes/origin/main",
            workflow,
        )
        self.assertIn(
            "git fetch --no-tags origin +refs/heads/main:refs/remotes/origin/main",
            workflow,
        )
        self.assertIn("git ls-remote --heads origin refs/heads/main", workflow)
        self.assertIn("captured_pr_base_sha=", workflow)
        self.assertIn("validated_main_snapshot_sha=", workflow)
        self.assertIn('git cat-file -p "$commit_sha"', workflow)
        self.assertIn('git cat-file -e "$parent2^{commit}"', workflow)
        self.assertIn('parent1="${parents[0]:-}"', workflow)
        self.assertIn('parent2="${parents[1]:-}"', workflow)
        self.assertIn('if [[ "${#parents[@]}" -ne 2 ]]; then', workflow)
        self.assertNotIn(r"\${parents", workflow)
        self.assertNotIn(
            'git rev-list --parents -n1 "$commit_sha"',
            workflow,
        )

    def test_gateway_validator_helpers_are_defined_once(self):
        validator = (
            ROOT / "scripts" / "check_commit_message.py"
        ).read_text(encoding="utf-8")
        for function in (
            "_is_git_ancestor",
            "_current_main_sha",
            "gateway_merge_failure_reason",
            "is_gateway_merge_commit",
            "validate_lockfile_automation_commit",
            "validate_contents_api_commit",
        ):
            self.assertEqual(
                1,
                validator.count(f"def {function}("),
                function,
            )
        self.assertIn("--unshallow", validator)


class ConventionalCommitTypeAllowlistTests(unittest.TestCase):
    def test_accepts_i18n_and_revert_with_the_full_issue_trailer(self):
        for kind in ("i18n", "revert"):
            subject = f"{kind}(dashboard): update worker status copy"
            message = f"{subject}\\n\\nIssue: #1617"
            with self.subTest(kind=kind):
                self.assertEqual([], validate_subject(subject))
                self.assertEqual([], validate(message))

    def test_rejects_unknown_types_and_keeps_issue_trailer_mandatory(self):
        self.assertTrue(validate_subject("unknown(dashboard): update worker status copy"))
        self.assertTrue(validate("i18n(dashboard): update worker status copy"))
        self.assertTrue(validate("revert(dashboard): update worker status copy\\n\\nIssue: #0"))


if __name__ == "__main__":
    unittest.main()
