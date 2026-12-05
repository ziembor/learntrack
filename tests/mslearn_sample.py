"""An invented Microsoft Learn transcript, as pasted from the page. Never put a real one in the repository.

Against the "alex" persona it renews AZ-500 (same credential name), and adds SC-200 and an older certification.
"""

CERT_HEADER = "Certification title\tCertification number\tEarned on\tExpires on"
EXAM_HEADER = "Exam title\tExam number\tPassed date"


def transcript(certs: list[tuple[str, ...]], exams: list[tuple[str, ...]]) -> str:
    return "\n".join([
        "Transcript", "Active certifications", "Passed exams",  # page navigation: must not be read as a table
        "Applied Skills", "Applied Skills Title\tCredential number\tEarned on",
        "Microsoft Applied Skills: Invented skill\tAAAA0000BBBB1111\tJan 20, 2025",
        "Active certifications", CERT_HEADER, *("\t".join(r) for r in certs), "Show less",
        "Passed exams", EXAM_HEADER, *("\t".join(r) for r in exams), "",
        "Feedback", "Was this page helpful?",
    ])


AZ500 = ("Microsoft Certified: Azure Security Engineer Associate", "AAA111-000001", "Dec 20, 2025", "Dec 20, 2027")
SC200 = ("Microsoft Certified: Security Operations Analyst Associate", "AAA111-000002", "Oct 30, 2026", "Oct 31, 2027")
LEGACY = ("Microsoft® Certified Solutions Expert: Invented Infrastructure", "AAA111-000003", "Dec 6, 2016", "N/A")
EXAMS = [
    ("Microsoft Security Operations Analyst", "SC-200", "Oct 30, 2026"),
    ("Microsoft Azure Security Technologies", "AZ-500", "Dec 20, 2025"),
    ("Implementing an Invented Server Infrastructure", "414", "Dec 6, 2016"),
    ("Networking Essentials", "058", "Feb 14, 2000"),
]
SAMPLE = transcript([AZ500, SC200, LEGACY], EXAMS)
