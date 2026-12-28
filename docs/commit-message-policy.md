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

The only commit-message exception is a two-parent merge commit authored by `mojtaba-repository-automation[bot]`, with the exact subject `Merge branch 'main' into <PR head ref>`. The PR event's captured base SHA must be an ancestor of the live current `main` SHA, and the merge commit's second parent must also be a commit on that live `main` history (the current main SHA or a historical main commit that Git proves is its ancestor). The validator fetches `origin/main` at validation time rather than treating a potentially stale event base SHA as the upper bound. The PR CI gate checks the exact bot author email, both parent SHAs, ancestry to live `main`, and the exact branch subject. The authorized merge gate still requires the PR's current base SHA to equal the current `main` SHA before merging; a historical update commit does not make a stale PR mergeable. The separate commit-identity gate still requires the approved bot login and the PR's `allow-automation-commits` authorization label. Human merge commits, non-merge bot commits, divergent second parents, and any other message continue to require the canonical Issue trailer and maintainer marker.
