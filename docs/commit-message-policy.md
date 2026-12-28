# Commit message policy

## Canonical format

The subject MUST match:

    <type>(<scope>): <summary>

- type is one of feat, fix, test, docs, refactor, perf, ci, build, chore, audit, quality, or style.
- scope is a lowercase ASCII component identifier; hyphens may separate words.
- summary begins with a lowercase ASCII letter, is non-empty, is at most 100 characters for the complete subject, and does not end in a period.
- A complete commit message MUST end with exactly one Issue: #N trailer, separated from the body by a blank line. N is a positive decimal issue number.
- If no body is needed, put one blank line between subject and trailer.
- Do not add a trailing newline to the message passed to the validator.
- Breaking changes are described in the body and use the conventional ! marker plus a BREAKING CHANGE: footer when applicable; the Issue trailer remains the final line.

Example:

    feat(dashboard): expose verified driver catalog

    Bind resolution to the immutable profile revision and digest.

    Issue: #742

Validate the complete message, not only its subject:
python3 scripts/check_commit_message.py --message-file .git/COMMIT_EDITMSG

## Enforcement and migration

The validator is a deterministic pre-creation gate. Run it before every commit-creation transport, including GitHub API/Connector and Gateway. Validate the exact bytes that will be submitted. Revalidate every new commit and the PR title/commit set before PR creation or update. CI is defense in depth; it does not replace pre-creation validation.

This policy applies prospectively. Do not rewrite merged/public history or another contributor's commits. Legacy branch and commit history is audited and classified separately.

## Narrow Gateway update-branch merge exception

The Gateway commit-message exception is a two-parent merge commit authored by `mojtaba-repository-automation[bot]`, with the exact subject `Merge branch 'main' into <PR head ref>`. The PR event's captured base SHA must be an ancestor of the live current `main` SHA, and the merge commit's second parent must also be a commit on that live `main` history (the current main SHA or a historical main commit that Git proves is its ancestor). The PR CI gate fetches the complete `origin/main` history explicitly, resolves its SHA, and verifies that the captured PR base is an ancestor of that main snapshot before checking commits. It passes the captured PR base and the fetched main SHA separately to the validator. This ensures historical Gateway merge second parents are checked against a complete, current main history rather than relying only on the PR-head checkout's available refs. The authorized merge gate independently requires the PR's current base SHA to equal live `main` before merging; a stale PR cannot merge merely because its historical update commit is valid. The CI check still verifies the exact bot author email, exactly two parents in the expected order, ancestry to the captured base/main snapshot, and exact branch subject. When a merge is rejected, the validator reports which fail-closed condition failed (allowlisted author, exactly two parents, SHA shape, captured-base ancestry, or second-parent ancestry) without exposing credentials. CI must preserve these diagnostics so an ancestry mismatch is not mistaken for a commit-message-format failure. The separate commit-identity gate still requires the approved bot login and the PR's `allow-automation-commits` authorization label. Human merge commits, non-merge bot commits, divergent second parents, and any other message continue to require the canonical Issue trailer and maintainer marker.


## Narrow Dependabot update-commit exception

Dependabot-generated commits are the only non-Gateway exception to the canonical Issue-trailer requirement. The validator accepts this exception only when the commit author email is exactly `49699333+dependabot[bot]@users.noreply.github.com`, the subject matches `chore(<scope>): bump <dependency>` with an optional `from <version> to <version>` suffix, the body contains exactly one `updated-dependencies:` block with at least one well-formed `dependency-name` and `dependency-version` record terminated by `...`, and the final line is exactly `Signed-off-by: dependabot[bot] <support@github.com>`. The T1 workflow routes only that exact author through this strict validator. The separate commit-identity gate independently requires the approved Dependabot login and the PR's `allow-automation-commits` authorization label. Lookalike authors, malformed metadata, missing sign-off, and all other commits continue to require the canonical final `Issue: #N` trailer.
