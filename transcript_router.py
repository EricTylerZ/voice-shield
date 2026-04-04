"""
Transcript Router — Categorize and route transcribed content to ecosystem projects.

After Voice Shield transcribes a recording, this module:
1. Categorizes the transcript by keyword matching against ecosystem project domains
2. Registers the transcript with compliance-inspector's document registry
3. Routes project-relevant content to the matching project's auto-agent outbox
"""

import requests

AUTO_AGENT_URL = "http://localhost:5000/api/mailbox/receive"

# Map ecosystem projects to keyword sets that indicate relevance.
# Keep lowercase — matching is case-insensitive.
PROJECT_KEYWORDS = {
    "sentinel": [
        "osint", "intelligence", "entity", "bounty", "bounties", "investigation",
        "findings", "mapping", "surveillance", "reconnaissance",
    ],
    "venetian-wheat": [
        "automotive", "vehicle", "car", "dealer", "compliance", "escalation",
        "lemon", "warranty", "repair", "mechanic",
    ],
    "good-riddance": [
        "trading", "fiat", "collapse", "strategy", "market", "crypto",
        "bitcoin", "gold", "silver", "hedge", "portfolio",
    ],
    "community-shield": [
        "website", "tenant", "site", "feedback", "community", "hosting",
        "page", "domain",
    ],
    "ez-merit-points": [
        "merit", "points", "milestone", "growth", "personal", "habit",
        "streak", "goal",
    ],
    "silver-shield": [
        "bookkeeping", "bank", "ledger", "transaction", "payment",
        "invoice", "expense", "income", "financial", "accounting",
    ],
}


def categorize_transcript(text):
    """Return a list of (project_id, matched_keywords) tuples for relevant projects."""
    lower = text.lower()
    matches = []
    for project, keywords in PROJECT_KEYWORDS.items():
        hit = [kw for kw in keywords if kw in lower]
        if hit:
            matches.append((project, hit))
    return matches


def _post_message(to_project, subject, body, category="transcript-routing"):
    """Send a message to a project via the auto-agent mailbox."""
    try:
        resp = requests.post(AUTO_AGENT_URL, json={
            "from_project": "voice-shield",
            "to_project": to_project,
            "subject": subject,
            "body": body,
            "category": category,
        }, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as e:
        print(f"    Route to {to_project} failed: {e}")
        return False


def register_with_compliance(entry_id, site, transcript, confidence, model_id):
    """Register a transcribed document with compliance-inspector's evidence dataweb."""
    subject = f"Transcript registered: {entry_id[:8]} from {site}"
    body = (
        f"Voice Shield transcribed a recording and is registering it for the document registry.\n\n"
        f"**Entry ID:** {entry_id}\n"
        f"**Source site:** {site}\n"
        f"**Vosk model:** {model_id}\n"
        f"**Confidence:** {confidence:.1%}\n"
        f"**Transcript excerpt:** {transcript[:300]}\n\n"
        f"Source attribution: voice-shield/vosk batch transcription"
    )
    return _post_message("compliance-inspector", subject, body, category="document-registry")


def route_to_projects(entry_id, site, transcript, matches):
    """Route transcript to matched ecosystem projects."""
    routed = []
    for project_id, keywords in matches:
        subject = f"Relevant transcript from {site}: {entry_id[:8]}"
        body = (
            f"Voice Shield transcribed a recording that appears relevant to your project.\n\n"
            f"**Entry ID:** {entry_id}\n"
            f"**Source site:** {site}\n"
            f"**Matched keywords:** {', '.join(keywords)}\n"
            f"**Transcript:** {transcript[:500]}\n\n"
            f"Review and act on this content under your own authority."
        )
        if _post_message(project_id, subject, body):
            routed.append(project_id)
    return routed


def route_transcript(entry_id, site, transcript, confidence, model_id):
    """
    Main entry point: categorize, register with compliance, and route.
    Returns a summary dict of routing actions taken.
    """
    summary = {"registered": False, "routed_to": [], "categories": []}

    if not transcript or transcript == "(no speech detected)":
        return summary

    # Always register with compliance-inspector
    summary["registered"] = register_with_compliance(
        entry_id, site, transcript, confidence, model_id
    )

    # Categorize and route to relevant projects
    matches = categorize_transcript(transcript)
    summary["categories"] = [(proj, kws) for proj, kws in matches]
    if matches:
        summary["routed_to"] = route_to_projects(entry_id, site, transcript, matches)

    return summary
