"""Related-skill evidence for missing job skills.

A related skill is resume evidence that is *relevant* to a missing job skill (for example
XGBoost is evidence of Machine Learning work) without being the same skill. Related
evidence is reported separately and never changes the exact skill-match score.
"""

# Missing job skill -> resume skills that count as related evidence for it.
# Keys and values use canonical names from skill_extractor.SKILL_CATALOG.
RELATED_SKILL_EVIDENCE: dict[str, tuple[str, ...]] = {
    "Machine Learning": (
        "XGBoost", "Scikit-learn", "PyTorch", "TensorFlow", "Keras", "Deep Learning",
        "NLP", "Computer Vision", "Hugging Face",
    ),
    "Deep Learning": ("PyTorch", "TensorFlow", "Keras", "Hugging Face", "Computer Vision"),
    "NLP": ("spaCy", "NLTK", "Hugging Face", "LLMs", "LangChain", "RAG"),
    "LLMs": ("LangChain", "RAG", "Hugging Face"),
    "Computer Vision": ("OpenCV",),
    "Python": ("Django", "Flask", "FastAPI", "Pandas", "NumPy", "PyTorch", "Scikit-learn", "pytest"),
    "JavaScript": ("TypeScript", "React", "Vue.js", "Angular", "Node.js", "Next.js", "Express.js"),
    "TypeScript": ("JavaScript", "Angular"),
    "React": ("Next.js", "Redux"),
    "Node.js": ("Express.js", "Next.js"),
    "Java": ("Spring Boot", "JUnit", "Kotlin"),
    "C#": ("ASP.NET",),
    "SQL": ("PostgreSQL", "MySQL", "SQLite", "SQL Server", "Oracle", "BigQuery", "Snowflake"),
    "PostgreSQL": ("MySQL", "SQL Server", "SQLite"),
    "MySQL": ("PostgreSQL", "SQL Server", "SQLite"),
    "AWS": ("Amazon S3", "Amazon EC2", "AWS Lambda", "DynamoDB"),
    "CI/CD": ("GitHub Actions", "GitLab CI", "Jenkins"),
    "GitHub Actions": ("GitLab CI", "Jenkins", "CI/CD"),
    "Git": ("GitHub", "GitLab"),
    "Kubernetes": ("Docker",),
    "CSS": ("Tailwind CSS", "Bootstrap"),
    "REST API": ("FastAPI", "Express.js", "Django", "Flask", "Spring Boot", "ASP.NET"),
    "Apache Spark": ("Pandas", "Apache Kafka"),
    # Design & UX
    "Figma": ("Adobe XD", "Framer", "InVision"),
    "Adobe XD": ("Figma",),
    "Prototyping": ("Figma", "Framer", "Adobe XD", "InVision"),
    "Wireframing": ("Figma", "Adobe XD", "Prototyping"),
    "Usability Testing": ("UX Research", "A/B Testing"),
    "UX Research": ("Usability Testing", "Personas", "Journey Mapping"),
    "Journey Mapping": ("User Flows", "Personas", "UX Research"),
    "Design Systems": ("UI Design",),
    "Product Design": ("UX Design", "UI Design", "Interaction Design"),
    "UX Design": ("Product Design", "Interaction Design", "UI Design"),
    "UI Design": ("Product Design", "UX Design", "Figma"),
}


def find_related_evidence(
    missing_skills: dict[str, list[str]] | None,
    resume_skills: dict[str, list[str]] | None,
) -> dict[str, list[str]]:
    """Map each missing job skill to the resume skills that provide related (not exact) evidence."""
    if not missing_skills or not resume_skills:
        return {}

    resume_lookup = {skill.casefold(): skill for items in resume_skills.values() for skill in items}
    related: dict[str, list[str]] = {}
    for items in missing_skills.values():
        for missing in items:
            evidence = [
                resume_lookup[candidate.casefold()]
                for candidate in RELATED_SKILL_EVIDENCE.get(missing, ())
                if candidate.casefold() in resume_lookup
            ]
            if evidence:
                related[missing] = evidence
    return related
