from dataclasses import dataclass
import re

# Ordered categories keep API responses and UI chip groups consistent.
SKILL_CATALOG: dict[str, dict[str, tuple[str, ...]]] = {
    "Programming Languages": {
        "Python": ("python", "python 3", "python3"),
        "JavaScript": ("javascript", "js"),
        "TypeScript": ("typescript", "ts"),
        "Java": ("java",),
        "C": ("c",),
        "C++": ("c++", "cpp"),
        "C#": ("c#", "c sharp", "csharp"),
        "Go": ("go", "golang"),
        "Rust": ("rust",),
        "Ruby": ("ruby",),
        "PHP": ("php",),
        "Swift": ("swift",),
        "Kotlin": ("kotlin",),
        "Scala": ("scala",),
        "R": ("r",),
        "SQL": ("sql",),
        "Bash": ("bash", "shell scripting"),
        "PowerShell": ("powershell",),
        "HTML": ("html", "html5"),
        "CSS": ("css", "css3"),
        "Dart": ("dart",),
        "MATLAB": ("matlab",),
    },
    "Frameworks & Libraries": {
        "React": ("react", "react.js", "reactjs"),
        "Next.js": ("next.js", "nextjs"),
        "Vue.js": ("vue.js", "vuejs", "vue"),
        "Angular": ("angular", "angularjs"),
        "Node.js": ("node.js", "nodejs", "node js"),
        "Express.js": ("express.js", "expressjs"),
        "FastAPI": ("fastapi",),
        "Django": ("django",),
        "Flask": ("flask",),
        "Spring Boot": ("spring boot", "springboot"),
        "ASP.NET": ("asp.net", "asp.net core", ".net", ".net core"),
        "Tailwind CSS": ("tailwind css", "tailwindcss", "tailwind"),
        "Bootstrap": ("bootstrap",),
        "Redux": ("redux",),
        "GraphQL": ("graphql",),
        "REST API": ("rest api", "rest apis", "restful api", "restful apis", "restful", "rest"),
        "Axios": ("axios",),
        "Vite": ("vite",),
        "pytest": ("pytest",),
        "JUnit": ("junit",),
    },
    "AI & Machine Learning": {
        "Machine Learning": ("machine learning", "ml"),
        "Deep Learning": ("deep learning",),
        "NLP": ("nlp", "natural language processing"),
        "Computer Vision": ("computer vision",),
        "PyTorch": ("pytorch",),
        "TensorFlow": ("tensorflow",),
        "Keras": ("keras",),
        "Scikit-learn": ("scikit-learn", "scikit learn", "sklearn"),
        "Pandas": ("pandas",),
        "NumPy": ("numpy",),
        "SciPy": ("scipy",),
        "Hugging Face": ("hugging face", "huggingface"),
        "LangChain": ("langchain",),
        "LLMs": ("llm", "llms", "large language model", "large language models"),
        "RAG": ("rag", "retrieval-augmented generation", "retrieval augmented generation"),
        "XGBoost": ("xgboost",),
        "spaCy": ("spacy",),
        "NLTK": ("nltk",),
        "OpenCV": ("opencv",),
        "PyMuPDF": ("pymupdf",),
    },
    "Databases": {
        "PostgreSQL": ("postgresql", "postgres"),
        "MySQL": ("mysql",),
        "SQLite": ("sqlite",),
        "MongoDB": ("mongodb", "mongo"),
        "Redis": ("redis",),
        "Elasticsearch": ("elasticsearch", "elastic search"),
        "DynamoDB": ("dynamodb",),
        "Oracle": ("oracle db", "oracle database"),
        "SQL Server": ("sql server", "ms sql server", "mssql"),
        "Cassandra": ("cassandra", "apache cassandra"),
        "Firebase": ("firebase", "firestore"),
        "Supabase": ("supabase",),
        "Snowflake": ("snowflake",),
        "BigQuery": ("bigquery",),
        "Apache Kafka": ("apache kafka", "kafka"),
        "Apache Spark": ("apache spark", "pyspark"),
    },
    "Cloud": {
        "AWS": ("aws", "amazon web services"),
        "Azure": ("azure", "microsoft azure"),
        "Google Cloud": ("google cloud", "google cloud platform", "gcp"),
        "Amazon S3": ("amazon s3", "aws s3", "s3"),
        "AWS Lambda": ("aws lambda",),
        "Amazon EC2": ("amazon ec2", "aws ec2", "ec2"),
        "Cloudflare": ("cloudflare",),
        "Vercel": ("vercel",),
        "Netlify": ("netlify",),
        "Heroku": ("heroku",),
    },
    "DevOps": {
        "Docker": ("docker", "docker compose"),
        "Kubernetes": ("kubernetes", "k8s"),
        "CI/CD": ("ci/cd", "ci cd"),
        "GitHub Actions": ("github actions",),
        "GitLab CI": ("gitlab ci", "gitlab ci/cd"),
        "Jenkins": ("jenkins",),
        "Terraform": ("terraform",),
        "Ansible": ("ansible",),
        "Git": ("git",),
        "GitHub": ("github",),
        "GitLab": ("gitlab",),
        "Linux": ("linux", "ubuntu"),
        "Nginx": ("nginx",),
        "Prometheus": ("prometheus",),
        "Grafana": ("grafana",),
    },
    "Networking": {
        "TCP/IP": ("tcp/ip", "tcpip"),
        "HTTP/HTTPS": ("http/https", "https", "http"),
        "DNS": ("dns",),
        "TLS/SSL": ("tls/ssl", "ssl/tls", "tls", "ssl"),
        "SSH": ("ssh",),
        "VPN": ("vpn",),
        "WebSockets": ("websocket", "websockets"),
        "gRPC": ("grpc",),
        "OAuth 2.0": ("oauth 2.0", "oauth2", "oauth"),
        "JWT": ("jwt", "json web token", "json web tokens"),
        "CORS": ("cors",),
        "Load Balancing": ("load balancing", "load balancer"),
        "Wireshark": ("wireshark",),
    },
    # Design tools and practices. Aliases are multi-word or tool names on purpose: single generic
    # words such as "research", "sketch" or "UI" would match ordinary resume prose.
    "Design & UX": {
        "Figma": ("figma",),
        "Adobe XD": ("adobe xd",),
        "Adobe Photoshop": ("adobe photoshop", "photoshop"),
        "Adobe Illustrator": ("adobe illustrator",),
        "Framer": ("framer",),
        "InVision": ("invision",),
        "Miro": ("miro",),
        "Product Design": ("product design", "product designer", "product designers"),
        "UX Design": ("ux design", "user experience design", "ux designer", "ui/ux", "ux/ui"),
        "UI Design": ("ui design", "user interface design", "visual design", "ui designer"),
        "UX Research": ("ux research", "user research", "design research", "user interviews"),
        "Usability Testing": ("usability testing", "usability tests", "usability test", "user testing"),
        "Prototyping": ("prototyping", "prototypes", "prototype"),
        "Wireframing": ("wireframing", "wireframes", "wireframe"),
        "Design Systems": ("design systems", "design system"),
        "Interaction Design": ("interaction design",),
        "Information Architecture": ("information architecture",),
        "Journey Mapping": ("journey mapping", "journey maps", "journey map", "user journeys", "customer journeys"),
        "User Flows": ("user flows", "user flow"),
        "Accessibility": ("accessibility", "wcag", "a11y"),
        "Design Thinking": ("design thinking",),
        "A/B Testing": ("a/b testing", "a/b tests", "a/b test"),
        "Personas": ("user personas", "personas"),
    },
}

# Short/ambiguous tokens require stricter hyphen/slash guards to avoid false positives
# such as "Objective-C", "R&D", or "c/o".
_STRICT_TOKENS = {"c", "r", "go", "js", "ts", "s3", "rag", "ml", "dns", "ssh", "vpn", "jwt"}

_DEFAULT_LEFT = r"(?<![A-Za-z0-9_+#.])"
_DEFAULT_RIGHT = r"(?![A-Za-z0-9_+#]|\.[A-Za-z0-9_])"
_STRICT_LEFT = r"(?<![A-Za-z0-9_+#&.-])"
_STRICT_RIGHT = r"(?![A-Za-z0-9_+#&-]|\.[A-Za-z0-9_])"


@dataclass(frozen=True)
class SkillExtractionResult:
    """Categorized technical skills extracted from resume text."""

    skills: dict[str, list[str]]
    skill_count: int


def _alias_to_pattern(alias: str) -> str:
    escaped = re.escape(alias).replace(r"\ ", r"\s+")
    if alias in _STRICT_TOKENS:
        if alias == "c":
            return rf"(?<!\ba/){_STRICT_LEFT}{escaped}(?!\s*/\s*o\b){_STRICT_RIGHT}"
        return f"{_STRICT_LEFT}{escaped}{_STRICT_RIGHT}"
    return f"{_DEFAULT_LEFT}{escaped}{_DEFAULT_RIGHT}"


def _build_matcher() -> tuple[re.Pattern[str], dict[str, tuple[str, str]]]:
    entries: list[tuple[str, str, str]] = []
    for category, skills in SKILL_CATALOG.items():
        for canonical, aliases in skills.items():
            for alias in aliases:
                entries.append((alias.lower(), category, canonical))

    # Match longest aliases first so multi-word skills consume spans before shorter ones
    # (e.g., "JavaScript" before "Java", "PostgreSQL" before "SQL", "Tailwind CSS" before "CSS").
    entries.sort(key=lambda item: (-len(item[0]), item[0]))

    group_lookup: dict[str, tuple[str, str]] = {}
    pattern_parts: list[str] = []
    for index, (alias, category, canonical) in enumerate(entries):
        group_name = f"s{index}"
        group_lookup[group_name] = (category, canonical)
        pattern_parts.append(f"(?P<{group_name}>{_alias_to_pattern(alias)})")

    combined = re.compile("|".join(pattern_parts), re.IGNORECASE)
    return combined, group_lookup


_SKILL_PATTERN, _GROUP_LOOKUP = _build_matcher()


def extract_skills(text: str | None) -> SkillExtractionResult:
    """Extract normalized, deduplicated technical skills grouped by category."""
    if not text or not text.strip():
        return SkillExtractionResult(skills={}, skill_count=0)

    found_by_category: dict[str, list[str]] = {category: [] for category in SKILL_CATALOG}
    seen_skills: set[str] = set()

    for match in _SKILL_PATTERN.finditer(text):
        group_name = match.lastgroup
        if not group_name:
            continue
        category, canonical = _GROUP_LOOKUP[group_name]
        if canonical in seen_skills:
            continue
        seen_skills.add(canonical)
        found_by_category[category].append(canonical)

    categorized = {category: items for category, items in found_by_category.items() if items}
    return SkillExtractionResult(skills=categorized, skill_count=len(seen_skills))
