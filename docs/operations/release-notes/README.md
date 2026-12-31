# Release-note generation

Generate a public, versioned Markdown summary from a reviewed Git commit range:

```sh
python tools/release_notes.py --version 0.1.3 --from v0.1.2 --to main \
  --output docs/operations/release-notes/0.1.3.md
```

The generator groups Conventional Commit subjects by component scope and commit type.
It preserves explicit Issue trailers and parenthesized pull-request references as links
to this repository. Commits without a supported Conventional Commit subject are omitted.

## Public-output safeguards

- Commits touching paths named `private`, `secrets`, `credentials`, `personal`,
  `participant-data`, `health-data`, or `raw-health` are omitted.
- Environment files, private-key/container formats, and common credential-bearing
  commit-message patterns are omitted.
- Commit messages containing email addresses or phone-number-like personal data are
  omitted. Author identities and raw commit bodies are never copied into the notes.
- The generator does not read working-tree files or include file contents. Review the
  generated notes before publishing; this filter is a safety boundary, not a substitute
  for the repository's public-content review.

Release notes are derived from commit metadata, not from claims about hardware,
clinical performance, scientific validation, or production availability.
