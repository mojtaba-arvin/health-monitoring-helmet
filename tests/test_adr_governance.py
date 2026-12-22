import json
import re
from pathlib import Path


ROOT = Path(__file__).parents[1]
ADR_DIR = ROOT / "docs" / "adr"
GOVERNANCE = ADR_DIR / "governance" / "README.md"
TEMPLATE = ADR_DIR / "governance" / "ADR-TEMPLATE.md"
REGISTER = ADR_DIR / "governance" / "review-register.json"
REVIEW = ADR_DIR / "governance" / "reviews" / "ADR-0028-2026-12-22.json"
SCHEMA = ROOT / "schemas" / "adr.schema.json"
ADR_PATTERN = re.compile(r"^([0-9]{4})-.+\.md$")


def _records():
    return json.loads(REGISTER.read_text(encoding="utf-8"))["records"]


def _adr_files():
    return sorted(path for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md") if path.is_file())


def test_all_active_adrs_use_the_canonical_schema():
    files = _adr_files()
    assert files
    for path in files:
        match = ADR_PATTERN.match(path.name)
        assert match, path
        text = path.read_text(encoding="utf-8")
        adr_id = match.group(1)
        header = "\n".join(text.splitlines()[:18])
        assert re.search(rf"^# ADR\\s+0*{int(adr_id)}(?:\\s|:|—|-)", text, re.MULTILINE), path
        status_match = re.search(r"^-\\s+(?:\\*\\*)?Status(?:\\*\\*)?\\s*:\\s*(.+)$", header, re.MULTILINE | re.IGNORECASE)
        assert status_match, path
        status = status_match.group(1)
        historical = bool(
            re.search(r"historical decision|superseded by", header, re.IGNORECASE)
            or re.search(r"^#.*superseded$", text.splitlines()[0], re.IGNORECASE)
        )
        if historical:
            continue
        has_date = bool(
            re.search(r"^-\\s+(?:\\*\\*)?(?:Date|Prepared)(?:\\*\\*)?\\s*:\\s*\\d{4}-\\d{2}-\\d{2}", header, re.MULTILINE | re.IGNORECASE)
            or re.search(r"\\b20\\d{2}-\\d{2}-\\d{2}\\b", status)
        )
        assert has_date, path
        headings = [line.lower() for line in text.splitlines() if line.startswith("## ")]
        has_context = any("context" in heading for heading in headings) or bool(re.search(r"^-\\s+(?:\\*\\*)?Context(?:\\*\\*)?\\s*:", header, re.MULTILINE | re.IGNORECASE))
        has_decision = any("decision" in heading or "recommendation" in heading for heading in headings) or bool(re.search(r"^-\\s+(?:\\*\\*)?Decision(?:\\*\\*)?\\s*:", header, re.MULTILINE | re.IGNORECASE))
        assert has_context, path
        assert has_decision, path

def test_significant_architecture_decisions_link_to_requirements_and_components():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    required = set(schema["required"])
    assert {"requirements", "components", "implementation_issues", "verification"} <= required
    template = TEMPLATE.read_text(encoding="utf-8")
    for section in ("Requirements:", "Implementation Issues:", "Verification:", "Decision owner:", "Alternatives considered", "Consequences"):
        assert section in template


def test_adrs_record_alternatives_consequences_owner_and_status():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    props = schema["properties"]
    assert {"status", "decision_owner", "alternatives", "consequences"} <= set(props)
    assert set(props["status"]["enum"]) == {"proposed", "accepted", "rejected", "superseded", "retired"}
    assert "superseded_by" in props


def test_periodic_review_identifies_stale_or_unreviewed_adrs():
    records = _records()
    files = {path.name[:4] for path in _adr_files()}
    indexed = {row["adr_id"].split("-")[1] for row in records}
    assert files == indexed
    reviewed = [row for row in records if row["review_status"] != "not_reviewed"]
    assert len(reviewed) == 1
    assert reviewed[0]["adr_id"] == "ADR-0028"
    assert reviewed[0]["last_reviewed"] == "2026-12-22"
    assert reviewed[0]["next_review_due"] == "2027-06-22"
    assert all(row["next_review_due"] is None for row in records if row["review_status"] == "not_reviewed")


def test_superseded_adrs_link_to_the_replacement_decision():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    rule = schema["allOf"][0]
    assert rule["if"]["properties"]["status"]["const"] == "superseded"
    assert "superseded_by" in rule["then"]["required"]
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "Superseded by:" in template


def test_demonstration_review_preserves_the_original_accepted_decision():
    review = json.loads(REVIEW.read_text(encoding="utf-8"))
    assert review["adr_id"] == "ADR-0028"
    assert review["outcome"] == "reaffirmed_with_followups"
    assert review["decision_status_after_review"] == "accepted"
    assert review["changes_to_original_adr"] == "none; historical decision text is preserved"
    assert review["follow_up_issues"] == [742, 740]
    assert review["next_review_due"] == "2027-06-22"


def test_documentation_ci_validates_adr_governance_artifacts():
    for path in (GOVERNANCE, TEMPLATE, REGISTER, REVIEW, SCHEMA):
        assert path.is_file()
    assert "[ADR template](ADR-TEMPLATE.md)" in GOVERNANCE.read_text(encoding="utf-8")
    assert "[review register](review-register.json)" in GOVERNANCE.read_text(encoding="utf-8")
