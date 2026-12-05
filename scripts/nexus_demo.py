"""Ingest and verify fictional records through ECHO's normal API."""

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.nexus_demo import BASE, FINAL, NEGATIVE, PROJECT, UPDATES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:18081")
    parser.add_argument("--origin", default="http://localhost:15181")
    parser.add_argument("--stage", choices=("base", "updates", "all", "verify"), default="all")
    parser.add_argument("--provider", action="store_true", help="Share non-private synthetic records with configured AI")
    args = parser.parse_args()
    if any(urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"} for url in (args.api, args.origin)):
        parser.error("The development identity importer targets loopback only.")
    with httpx.Client(base_url=args.api, headers={"Origin": args.origin}, timeout=120) as client:
        def call(method, route, **kwargs):
            response = client.request(method, "/api/" + route, **kwargs)
            response.raise_for_status()
            return response.json()

        def login(department):
            profile = call("POST", f"auth/demo/{department}")
            assert profile["mode"] == "department_demo"
            return profile

        batches = {"all": BASE + UPDATES + FINAL, "base": BASE, "updates": UPDATES, "verify": []}
        for department, doc in batches[args.stage]:
            login(department)
            body = doc.model_copy(update={"share_with_provider": args.provider and doc.visibility != "PRIVATE"})
            result = call("POST", "documents/ingest", json=body.model_dump(mode="json"))
            print(f'{department}: {doc.title} [{result["mode"]}]')
        if args.stage not in {"all", "verify"}:
            return
        seen = set()
        for department in ("engineering", "finance", "security", "product"):
            profile = login(department)
            alerts = call("GET", "intelligence")
            types = {item["mechanism"] for item in alerts}
            seen.update(types)
            print(f'{profile["department_name"]}: {", ".join(sorted(types)) or "no routed alerts"}')
        expected = {"ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"}
        if expected - seen:
            raise SystemExit(f"Missing mechanisms: {sorted(expected - seen)}")
        response = call("POST", "guard/evaluate", json={"project": PROJECT, "service": "workplace", "text": NEGATIVE})
        assert response["verdict"] == "SILENT" and not response["intelligence"], response
        print("Negative control: SILENT, zero intelligence alerts.")


if __name__ == "__main__":
    main()
