import argparse
import json
import sys

import requests


def _contains(text: str, expected: str) -> bool:
    return expected.lower() in text.lower()


def run_case(backend_url: str, case: dict) -> tuple[bool, list[str]]:
    response = requests.post(
        f"{backend_url}/strategy",
        json={"query": case["query"], "history": case.get("history", [])},
        timeout=90,
    )
    errors = []
    if response.status_code != 200:
        return False, [f"HTTP {response.status_code}: {response.text}"]

    data = response.json()
    answer = data.get("answer", "")
    citations = data.get("citations", [])
    citation_text = "\n".join(citations)
    combined_text = f"{answer}\n{citation_text}"

    if case.get("expect_no_citations") and citations:
        errors.append(f"expected no citations, got {citations}")

    expected_source = case.get("expected_source")
    if expected_source and not _contains(citation_text, expected_source):
        errors.append(f"expected citation source {expected_source}, got {citations}")

    for forbidden_source in case.get("forbidden_sources", []):
        if _contains(citation_text, forbidden_source):
            errors.append(f"forbidden citation source appeared: {forbidden_source}")

    for keyword in case.get("required_keywords", []):
        if not _contains(combined_text, keyword):
            errors.append(f"missing keyword: {keyword}")

    return not errors, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-url", default="http://localhost:8000")
    parser.add_argument("--cases", default="eval/rag_regression_cases.example.json")
    args = parser.parse_args()

    with open(args.cases, encoding="utf-8") as f:
        cases = json.load(f)

    failures = 0
    for case in cases:
        ok, errors = run_case(args.backend_url, case)
        status = "PASS" if ok else "FAIL"
        print(f"{status} {case['name']}")
        for error in errors:
            print(f"  - {error}")
        if not ok:
            failures += 1

    print(f"\n{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
