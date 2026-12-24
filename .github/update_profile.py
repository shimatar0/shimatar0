"""Refresh both profile cards with public GitHub statistics."""

import json
import os
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
ET.register_namespace("", "http://www.w3.org/2000/svg")


def query(fields):
    result = subprocess.check_output([
        "gh", "api", "graphql", "-f",
        'query=query { user(login: "shimatar0") { ' + fields + ' } }',
    ])
    response = json.loads(result)
    if response.get("errors"):
        raise RuntimeError("Incomplete GitHub API response")
    return response["data"]["user"]


def statistics():
    profile = query("""
        repositories(privacy: PUBLIC, isFork: false, ownerAffiliations: [OWNER]) {
            totalCount
        }
        contributionsCollection { contributionYears }
    """)
    years = profile["contributionsCollection"]["contributionYears"]
    if not years or not all(type(year) is int for year in years):
        raise ValueError("Missing contribution years")

    # Each contributionsCollection is limited to one year. Batch the years
    # into a single request and require every result before updating either SVG.
    totals = query(" ".join(f"""
        y{year}: contributionsCollection(
            from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z"
        ) {{ contributionCalendar {{ totalContributions }} }}
    """ for year in years))
    counts = [totals[f"y{year}"]["contributionCalendar"]["totalContributions"]
              for year in years]
    repos = profile["repositories"]["totalCount"]
    if any(type(n) is not int or n < 0 for n in [repos, *counts]):
        raise ValueError("Invalid profile statistics")
    return {"repos": f"{repos:,}", "contributions": f"{sum(counts):,}"}


def update_cards(values):
    changes = {}
    for theme in ("light", "dark"):
        path = ASSETS / f"whoami-{theme}.svg"
        root = ET.parse(path).getroot()
        fields = {node.get("id"): node for node in root.iter() if node.get("id")}
        if all(fields[key].text == value for key, value in values.items()):
            continue
        for key, value in values.items():
            fields[key].text = value
        # Show the last change, so a new month alone never creates a commit.
        fields["updated"].text = datetime.now(timezone.utc).strftime("%b %Y")
        changes[path] = ET.tostring(root, encoding="unicode") + "\n"
    for path, svg in changes.items():
        path.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    # A developer's personal gh login may see more than the public profile.
    if os.getenv("GITHUB_ACTIONS") != "true" or not os.getenv("GH_TOKEN"):
        raise SystemExit("Run the profile workflow with its repository token.")
    update_cards(statistics())
