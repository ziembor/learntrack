"""Starter lists for the Development page (ADR-26): suggestions to accept, change or ignore.

Codes are stored with the items a learner adds, so never rename or reuse one. Each entry is
(code, title, knowledge area, suggested perspective, target): a skill's target level from 1 to 4, or for a practice
the suggested frequency as text.
"""

from __future__ import annotations

from typing import Any

_Entry = tuple[str, str, str, str, int | str]

_SECURITY: tuple[_Entry, ...] = (
    ("sec-network-basics", "Networking for defenders: TCP/IP, DNS, TLS, proxies", "Security", "yesterday", 3),
    ("sec-os-logging", "Windows and Linux logging: what is recorded, where, and for how long", "Security", "yesterday", 3),
    ("sec-identity", "Identity attacks and defences: phishing, token theft, privileged access", "Security", "yesterday", 3),
    ("sec-incident", "Incident response: contain, investigate, recover, report", "Security", "today", 3),
    ("sec-detection", "Detection engineering: write, test and tune detection rules", "Security", "today", 3),
    ("sec-vulnerability", "Vulnerability management based on real risk", "Security", "today", 3),
    ("sec-cloud", "Cloud security posture and configuration review", "Security", "today", 3),
    ("sec-threat-model", "Threat modelling of a new system or change", "Security", "year", 3),
    ("sec-automation", "Automating security work with scripts and APIs", "Operations", "year", 3),
    ("sec-regulation", "Regulation and frameworks that apply to my organisation, e.g. NIS2, ISO 27001", "Compliance", "year", 2),
    ("sec-ai-systems", "Securing AI systems: prompt injection, data exposure, agent permissions", "AI", "year", 2),
    ("sec-pqc", "Post-quantum cryptography: inventory and migration planning", "Security", "future", 2),
    ("sec-hunt", "Hunt for one threat hypothesis in the logs", "Security", "today", "every month"),
    ("sec-tabletop", "Run or join an incident tabletop exercise", "Security", "year", "every quarter"),
)

_MESSAGING: tuple[_Entry, ...] = (
    ("msg-mail-flow", "SMTP and mail flow troubleshooting: headers, NDRs, queues, connectors", "Operations", "yesterday", 4),
    ("msg-authentication", "Email authentication: SPF, DKIM, DMARC", "Security", "yesterday", 3),
    ("msg-certificates", "Certificates: requests, renewal, TLS troubleshooting", "Security", "yesterday", 3),
    ("msg-powershell", "PowerShell: safe, repeatable scripts with error handling and logging", "Operations", "today", 3),
    ("msg-exchange-hybrid", "Exchange Online and hybrid operation", "Operations", "today", 3),
    ("msg-entra", "Microsoft Entra ID: Conditional Access and app registrations", "Security", "today", 3),
    ("msg-protection", "Mail protection: anti-phishing, attachments, quarantine", "Security", "today", 3),
    ("msg-purview", "Retention, eDiscovery and data loss prevention in Microsoft Purview", "Compliance", "year", 3),
    ("msg-graph", "Microsoft Graph: automation with least-privilege permissions", "Operations", "year", 3),
    ("msg-config-as-code", "Tenant configuration as code, with drift checks", "Operations", "year", 2),
    ("msg-copilot", "Preparing a tenant for AI assistants: oversharing, labels, permissions", "AI", "year", 2),
    ("msg-service-design", "Designing a messaging service: availability, cost, exit plan", "Strategy", "future", 3),
    ("msg-message-center", "Read the Microsoft 365 message center and plan for changes", "Operations", "today", "every week"),
    ("msg-expiry-check", "Check expiring certificates and app secrets", "Operations", "yesterday", "every month"),
)

_CLOUD: tuple[_Entry, ...] = (
    ("cld-linux", "Linux administration and shell", "Operations", "yesterday", 3),
    ("cld-git", "Git: branches, reviews, recovering from mistakes", "Operations", "yesterday", 3),
    ("cld-network", "Cloud networking: routing, private access, DNS", "Operations", "yesterday", 3),
    ("cld-iac", "Infrastructure as code: modules, state, safe changes", "Operations", "today", 3),
    ("cld-cicd", "CI/CD pipelines: tests, secrets, safe rollout and rollback", "Operations", "today", 3),
    ("cld-containers", "Containers and Kubernetes: build, run, debug", "Operations", "today", 3),
    ("cld-observability", "Monitoring with metrics, logs and traces; useful alerts", "Operations", "today", 3),
    ("cld-postgresql", "PostgreSQL: backups, restore, query plans, upgrades", "Operations", "year", 3),
    ("cld-supply-chain", "Software supply chain: dependencies, signed builds, SBOM", "Security", "year", 2),
    ("cld-cost", "Cloud cost: find it, explain it, reduce it", "Strategy", "year", 2),
    ("cld-ai-platform", "Running AI workloads: hosting, evaluation, limits, cost", "AI", "future", 2),
    ("cld-platform", "Platform engineering: self-service for other teams", "Strategy", "future", 2),
    ("cld-restore-test", "Test a restore from backup", "Operations", "yesterday", "every quarter"),
    ("cld-patching", "Update dependencies and base images", "Security", "today", "every month"),
)

_WORKING: tuple[_Entry, ...] = (
    ("wrk-writing", "Clear writing: short messages, decisions, documentation", "Strategy", "yesterday", 3),
    ("wrk-presenting", "Explaining technical topics to non-technical people", "Strategy", "today", 3),
    ("wrk-prioritising", "Prioritising, and saying no with a reason", "Strategy", "today", 3),
    ("wrk-ai-assistants", "Working with AI assistants: good instructions, checking results, data rules", "AI", "today", 3),
    ("wrk-mentoring", "Mentoring and giving useful feedback", "Strategy", "year", 3),
    ("wrk-leading", "Leading a project without formal authority", "Strategy", "future", 3),
    ("wrk-document-fixes", "Write down the cause and the fix after each solved problem", "Operations", "yesterday", "after each problem"),
    ("wrk-focus-time", "Protected time for learning", "Strategy", "today", "2 hours every week"),
    ("wrk-decision-log", "Record important decisions and the reasons for them", "Strategy", "today", "for each decision"),
    ("wrk-peer-review", "Ask for a review of my own work, and review a colleague's", "Operations", "today", "every week"),
    ("wrk-retrospective", "Look back: what worked, what to change", "Strategy", "today", "every month"),
    ("wrk-share", "Share something learned: a talk, a post or a demo", "Strategy", "year", "every quarter"),
    ("wrk-review-plan", "Review this development plan", "Strategy", "year", "every quarter"),
)

STARTER_LISTS: dict[str, tuple[_Entry, ...]] = {
    "Security engineer": _SECURITY,
    "Messaging and Microsoft 365 administrator": _MESSAGING,
    "Cloud and DevOps engineer": _CLOUD,
    "Working practices (any role)": _WORKING,
}


def _item(entry: _Entry) -> dict[str, Any]:
    code, title, area, perspective, target = entry
    base = {"starter_code": code, "title": title, "knowledge_area": area, "perspective": perspective}
    if isinstance(target, int):
        return base | {"kind": "skill", "target_level": target}  # no current level: the learner has to assess it
    return base | {"kind": "practice", "frequency": target}


STARTERS: dict[str, dict[str, Any]] = {e[0]: _item(e) for entries in STARTER_LISTS.values() for e in entries}


def suggestions(list_name: str, taken: set[str]) -> list[dict[str, Any]]:
    """What a starter list still has to offer someone who already added the `taken` codes."""
    return [dict(STARTERS[e[0]]) for e in STARTER_LISTS[list_name] if e[0] not in taken]
