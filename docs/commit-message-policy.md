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

## One-time firmware lockfile automation exception

T1 accepts one historical GitHub Actions-generated lockfile commit only: SHA
e04012fd74c7ae146150ce05f42f85d4caccb084, author email
41898282+github-actions[bot]@users.noreply.github.com, exact subject
chore(firmware): pin standalone BSP lockfiles, and exact final trailer Issue: #935.
The commit must change exactly these four files and no others:
- crates/helmet-bsp-esp32s3/Cargo.lock
- crates/helmet-bsp-rp2040-pico/Cargo.lock
- crates/helmet-bsp-stm32h753zi/Cargo.lock
- crates/helmet-bsp-stm32wl55jc/Cargo.lock

This commit is unsigned; the policy does not claim a verified signature or grant
general trust to github-actions[bot]. The exception is pinned to the immutable
commit SHA, author, complete message, and exact changed-path set. The firmware
lockfile and target-build checks still validate the resulting dependency state.
Any other GitHub Actions commit, SHA, author, message, or changed path remains
subject to the ordinary strict commit-message and identity gates.

## One-time immutable GitHub Contents API commit exception

T1 accepts one immutable maintainer Contents API commit retained on PR #1602:
SHA `3fff2cfa409a09ef01fbf24406bacbd1c8ed89b6`, author email
`m.arvin@live.com`, exact message
`test(plan): reconcile completed task evidence with merged PRs`, and exactly
one changed path: `tests/test_task_graph.py`. It is valid only on the exact
`fix/issue-968` PR head. The commit was created before the commit-message
pre-creation check was applied to the Contents API transport. It is not rewritten
because repository policy prohibits history rewriting; instead, the validator
pins its SHA, author, message, branch and changed-path set. No other Contents API
commit is exempt, and all subsequent commits require the ordinary Issue trailer.

## Narrow Gateway update-branch merge exception

The Gateway commit-message exception is a two-parent merge commit authored by
mojtaba-repository-automation[bot], with the exact subject "Merge branch 'main' into <PR head ref>".
For ordinary updates, the referenced ref must be the current PR head. Two narrowly
scoped replacement-PR migrations retain historical Gateway merge commits from
superseded source refs: `ci/issue-935` is accepted only while validating current
head `ci/issue-1526`, and `feat/issue-1013` is accepted only while validating
current head `feat/issue-1528`. These mappings are explicit in
`scripts/check_commit_message.py`; they are not branch-creation permissions and
do not authorize any other ref, PR, or commit message. Each historical commit
still must have the exact Gateway App author, exactly two parents, a captured
base that is an ancestor of live main, and a second parent on live main. No
history is rewritten or bot/identity/ancestry check weakened.
The PR event's captured base SHA must be an ancestor of the live current main SHA,
and the merge commit's second parent must also be a commit on that live main history.
Before validating commits, T1 checks whether the checkout is shallow; if so, it
fetches the complete origin/main history with git fetch --unshallow, then resolves
the current main SHA. It reads parent headers from the raw commit object with
git cat-file -p rather than relying on git rev-list --parents, which can omit
unavailable parents in a shallow checkout. For Gateway-authored commits it requires
exactly two parent headers and verifies that the second-parent commit object is
locally available (fetching that exact object from origin if necessary) before
running the strict ancestry validator. The validator receives the captured PR base
and fetched live-main SHA separately; it checks the exact bot author, two-parent
count, full lowercase SHA shape, captured-base ancestry, second-parent ancestry,
and exact branch subject. Failures report the specific rejected condition, and the
workflow fails closed rather than falling back to the ordinary Issue-trailer
validator for a malformed Gateway merge. The authorized merge gate independently
requires the PR's current base SHA to equal live main; a stale PR cannot merge
merely because its historical update commit is valid. The separate commit-identity
gate still requires the approved bot login and the PR's allow-automation-commits
authorization label. Human merge commits, non-merge bot commits, divergent second
parents, and any other message continue to require the canonical Issue trailer
and maintainer marker.


## Narrow Dependabot update-commit exception

Dependabot-generated commits are the only non-Gateway exception to the canonical Issue-trailer requirement. The validator accepts this exception only when the commit author email is exactly `49699333+dependabot[bot]@users.noreply.github.com`, the subject matches `chore(<scope>): bump <dependency>` with an optional `from <version> to <version>` suffix, the body contains exactly one `updated-dependencies:` block with at least one well-formed `dependency-name` and `dependency-version` record terminated by `...`, and the final line is exactly `Signed-off-by: dependabot[bot] <support@github.com>`. The T1 workflow routes only that exact author through this strict validator. The separate commit-identity gate independently requires the approved Dependabot login and the PR's `allow-automation-commits` authorization label. Lookalike authors, malformed metadata, missing sign-off, and all other commits continue to require the canonical final `Issue: #N` trailer.
