"""Synthetic sample data for the public demo. All fictional: nobody here is a
real person, so visitors can try TalentFlow without pasting anyone's data."""

SAMPLE_JD = """Senior Backend Engineer

Required:
- 5+ years building distributed systems in production
- Strong proficiency in Python
- Experience designing and operating REST APIs
- Experience with PostgreSQL or another relational database

Nice to have:
- Experience with Kubernetes
- Experience mentoring junior engineers
"""

SAMPLE_RESUMES = {
    "strong": {
        "label": "Strong match",
        "resume": """Jane Doe
Senior Software Engineer, Acme Corp (2018-2024)
- Built and operated distributed systems handling 50M+ requests/day using Python
- Designed and maintained REST APIs consumed by 10+ internal teams
- Owned PostgreSQL schema design and migrations for the core billing service
- Ran the team's Kubernetes deployments and mentored two junior engineers
- 6 years of professional software engineering experience
""",
    },
    "weak": {
        "label": "Weak match",
        "resume": """Sam Rivera
Junior Web Developer, Brightside Studio (2023-2024)
- Built marketing websites with HTML, CSS and JavaScript
- Edited WordPress themes and plugins for small-business clients
- Completed a 12-week web development bootcamp in 2023
- 1 year of professional experience
""",
    },
    "borderline": {
        "label": "Borderline",
        "resume": """Alex Chen
Backend Engineer, Meridian Labs (2019-2024)
- Led backend services running across multiple regions for a logistics platform
- Wrote Python services and a REST API used by mobile and web clients
- Managed PostgreSQL databases, including schema design and query tuning
- 5 years of professional experience
""",
    },
}
