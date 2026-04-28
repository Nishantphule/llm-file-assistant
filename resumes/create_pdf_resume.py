"""
Helper script to generate resume_alice_kumar.pdf using reportlab.
Run once: python resumes/create_pdf_resume.py
"""
from pathlib import Path

RESUME_TEXT = """\
Alice Kumar
Email: alice.kumar@email.com | Phone: (555) 678-9012 | LinkedIn: linkedin.com/in/alicekumar
Location: Boston, MA

SUMMARY
-------
Software engineer and technical lead with 9 years of experience across full-stack development,
system design, and engineering management. Comfortable in Python, Java, and JavaScript
ecosystems. Advocate for test-driven development and continuous delivery practices.

SKILLS
------
Languages   : Python, Java, JavaScript, TypeScript, SQL
Frameworks  : Spring Boot, Django, React, Express
Data & ML   : pandas, scikit-learn, Apache Spark, Kafka
Databases   : PostgreSQL, MySQL, DynamoDB, Elasticsearch
Cloud       : AWS (Lambda, RDS, SQS, CloudFront), Azure
Leadership  : Agile/Scrum, OKRs, team mentoring, technical roadmap planning

EXPERIENCE
----------
Engineering Manager / Tech Lead — InsightCore, Boston, MA (2020 – Present)
  • Managed cross-functional team of 10 engineers delivering Python/Django SaaS platform
    used by 500+ enterprise clients.
  • Drove architectural decisions that scaled the platform from 10 K to 1 M+ monthly active
    users with zero additional headcount.
  • Introduced SLO-based reliability culture; reduced production incidents by 65 % in
    12 months through improved monitoring (Datadog) and runbook automation in Python.

Senior Software Engineer — Globex Systems, Cambridge, MA (2017 – 2020)
  • Built Java microservices (Spring Boot) integrated with Python-based analytics engine
    for real-time fraud detection on 5 M daily transactions.
  • Designed multi-tenant data isolation layer in PostgreSQL supporting 3000+ tenants.
  • Mentored 3 junior engineers; established weekly tech talks and pair-programming sessions.

Software Engineer — StartupHub, Remote (2015 – 2017)
  • Developed React + Node.js features for early-stage B2B collaboration tool.
  • Wrote Python scripts for customer data migration between legacy and new PostgreSQL schema.

EDUCATION
---------
M.S. Computer Science — Boston University, 2015
  • Thesis: Distributed Caching Strategies for High-Traffic Web Applications
B.S. Information Systems — Tufts University, 2013
  • GPA: 3.9 / 4.0
"""

def generate_pdf(output_path: str) -> None:
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.enums import TA_LEFT

        doc = SimpleDocTemplate(
            output_path,
            pagesize=LETTER,
            leftMargin=0.75 * inch,
            rightMargin=0.75 * inch,
            topMargin=0.75 * inch,
            bottomMargin=0.75 * inch,
        )

        styles = getSampleStyleSheet()
        mono = ParagraphStyle(
            "Mono",
            parent=styles["Normal"],
            fontName="Courier",
            fontSize=9,
            leading=13,
            alignment=TA_LEFT,
        )

        story = []
        for line in RESUME_TEXT.splitlines():
            # Replace spaces so leading whitespace isn't collapsed by reportlab
            story.append(Paragraph(line.replace(" ", "&nbsp;") or "&nbsp;", mono))

        doc.build(story)
        print(f"PDF written to: {output_path}")

    except ImportError:
        # reportlab not available — write as plain text with .pdf extension
        Path(output_path).write_text(RESUME_TEXT, encoding="utf-8")
        print(f"reportlab not found; wrote plain-text PDF to: {output_path}")


if __name__ == "__main__":
    out = Path(__file__).parent / "resume_alice_kumar.pdf"
    generate_pdf(str(out))
