"""Structured job-description requirements.

The skill matcher only sees catalog skills. A job description also asks for years of experience,
a portfolio, soft skills, a degree or a domain, and it says which items are required and which
are a plus. This module splits the description into lines, decides each line's priority from its
section heading or wording, extracts what it can, and checks each requirement against the resume.

Lines that ask for something but match nothing are reported as unrecognized, so a high score is
never presented as a complete assessment when much of the description could not be checked.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from app.services.related_skills import find_related_evidence
from app.services.skill_extractor import extract_skills

MANDATORY = "mandatory"
NICE_TO_HAVE = "nice_to_have"
UNSPECIFIED = "unspecified"
_PRIORITY_RANK = {UNSPECIFIED: 0, NICE_TO_HAVE: 1, MANDATORY: 2}

MET = "met"
MISSING = "missing"
UNVERIFIED = "unverified"

# Fewer recognized requirements than this, or under half of the requirement lines recognized,
# makes the assessment "limited".
MIN_REQUIREMENTS_FOR_ASSESSMENT = 3
MIN_RECOGNIZED_LINE_SHARE = 0.5
MAX_LINE_CHARS = 220

SOFT_SKILL_CATALOG: dict[str, tuple[str, ...]] = {
    "Communication": (
        "communication", "communicate", "communicator", "presentation skills", "storytelling",
        "written and verbal",
    ),
    "Collaboration": (
        "collaboration", "collaborate", "collaborated", "collaborating", "collaborative", "cross-functional",
        "cross functional", "work closely with", "working closely with", "worked closely with",
        "teamwork", "team player", "partner with", "partnered with", "partnering with",
    ),
    "Leadership": (
        "leadership", "mentor", "mentored", "mentoring", "mentorship", "lead a team", "led a team",
        "leading a team", "people management",
    ),
    "Problem Solving": ("problem solving", "problem-solving", "problem solver", "analytical thinking", "critical thinking"),
    "Stakeholder Management": ("stakeholder", "stakeholders"),
    "Attention to Detail": ("attention to detail", "detail-oriented", "detail oriented", "eye for detail"),
    "Ownership": ("ownership", "self-starter", "self starter", "take initiative", "took initiative"),
    "Adaptability": ("adaptability", "adaptable", "comfortable with ambiguity", "fast-paced"),
    "Time Management": ("time management", "prioritization", "prioritize", "prioritise"),
}

DOMAIN_CATALOG: dict[str, tuple[str, ...]] = {
    "Data-rich products": ("data-rich", "data rich", "data-heavy", "data heavy", "data-intensive"),
    "SaaS": ("saas",),
    "B2B": ("b2b",),
    "Consumer products": ("b2c", "consumer-facing", "consumer products"),
    "Fintech": ("fintech", "financial services"),
    "Healthcare": ("healthcare", "health tech", "healthtech"),
    "E-commerce": ("e-commerce", "ecommerce"),
    "Enterprise software": ("enterprise software", "enterprise products", "enterprise saas"),
    "Mobile apps": ("mobile app", "mobile apps", "mobile products", "ios and android"),
}

_PORTFOLIO_RE = re.compile(r"\bportfolio\b|\bcase stud(?:y|ies)\b|\bwork samples?\b|\bdribbble\b|\bbehance\b", re.IGNORECASE)
# Evidence that a portfolio shows design work: design-portfolio hosts, design case studies, or a
# portfolio described as design / UX / UI work. A plain "portfolio" link alone is not enough for a design role.
_DESIGN_PORTFOLIO_RE = re.compile(
    r"\bdribbble\b|\bbehance\b|\bcase stud(?:y|ies)\b"
    r"|\b(?:design|ux|ui|ui/ux|ux/ui|product design|visual design)\s+portfolio\b"
    r"|\bportfolio\s+of\s+(?:design|ux|ui|product design)\b",
    re.IGNORECASE,
)
# Resume design skills that, together with a portfolio, make it plausibly a design portfolio.
MIN_DESIGN_SKILLS_FOR_PORTFOLIO = 2
_DESIGN_ROLE_RE = re.compile(r"\b(?:designer|design|ux|ui|user experience|user interface|researcher)\b", re.IGNORECASE)
_ROLE_TITLE_RE = re.compile(
    r"\b(?:looking for|hiring|seeking|searching for|join (?:us|our team) as|role of|position of|opening for)\s+"
    r"(?:an?\s+|our\s+|the\s+)?(?:(?:experienced|talented|skilled|motivated|passionate)\s+)?"
    r"(?P<role>[A-Za-z][\w/&+-]*(?:\s+[A-Za-z][\w/&+-]*){0,3}?)"
    r"(?=\s+(?:to|who|with|that|for|in|at|on|and)\b|\s*[,.;:!(]|\s*$)",
    re.IGNORECASE | re.MULTILINE,
)
DESIGN_SKILL_CATEGORY = "Design & UX"
_DEGREE_RE = re.compile(
    r"\b(?P<level>bachelor(?:'|’)?s?|master(?:'|’)?s?|ph\.?d|mba|b\.?\s?tech|m\.?\s?tech|b\.?\s?e\.?|degree)\b",
    re.IGNORECASE,
)
_EXPERIENCE_RE = re.compile(
    r"(?P<years>\d{1,2})\s*\+?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b"
    r"(?:\s+of)?(?P<field>[^.;:,\n]{0,60}?)\s*\bexperience\b"
    r"(?:\s+(?:in|with)\s+(?P<field_after>[a-z][a-z /&+-]{1,40}))?",
    re.IGNORECASE,
)
# Same shape in resume text, e.g. "5+ years of experience" or "4 years of UX design experience".
_RESUME_YEARS_RE = re.compile(
    r"(?P<years>\d{1,2})\s*\+?\s*(?:years?|yrs?)\b(?:\s+of)?[^.;\n]{0,50}?\bexperience\b",
    re.IGNORECASE,
)

# A line counts as a requirement line outside known sections only if it uses requirement wording.
_REQUIREMENT_CUE_RE = re.compile(
    r"\b(?:experience|experienced|proficien\w*|familiar\w*|knowledge|skills?|abilit\w*|able to|must|"
    r"required|requirements?|expert\w*|years?|degree|portfolio|strong|solid|understanding of|"
    r"looking for|you have|you(?:'|’)ll|you will)\b",
    re.IGNORECASE,
)
_MANDATORY_CUE_RE = re.compile(
    r"\b(?:must|required|requires|mandatory|essential|minimum|need(?:s|ed)? to have|expected to have)\b",
    re.IGNORECASE,
)
_NICE_CUE_RE = re.compile(
    r"\b(?:is|are|would be|as) an? (?:big |huge |strong )?plus\b"
    r"|\b(?:would be|is|are)\s+(?:helpful|advantageous)\b"
    r"|\bnice[ -]to[ -]have\b|\bpreferred\b|\bpreferable\b|\bbonus\b"
    r"|\bideally\b|\bdesirable\b|\bnot required\b|\boptional\b|\bgood[ -]to[ -]have\b|\bplus if\b",
    re.IGNORECASE,
)
_NICE_QUALIFIER_RE = re.compile(
    r"\b(?:nice[ -]to[ -]haves?|preferred|optional|bonus|good[ -]to[ -]have|desirable|pluses|extra credit)\b",
    re.IGNORECASE,
)
_MANDATORY_QUALIFIER_RE = re.compile(
    r"\b(?:required|must[ -]haves?|essential|mandatory|minimum)\b",
    re.IGNORECASE,
)

_HEADING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("nice", re.compile(
        r"(?:additional\s+)?(?:nice[ -]to[ -]haves?|bonus|preferred|optional|good[ -]to[ -]have|desired)"
        r"(?:\s+(?:technical|core|additional|extra))?"
        r"(?:\s+(?:skills|qualifications|requirements|experience|background|points))?"
        r"|pluses|extra credit|desirable|would be (?:great|nice)|it(?:'|’)s a plus",
        re.IGNORECASE,
    )),
    ("requirements", re.compile(
        r"(?:required|must[ -]haves?|essential|mandatory|minimum|core)"
        r"(?:\s+(?:technical|core|key|basic))?"
        r"(?:\s+(?:skills|qualifications|requirements|experience|background))?"
        r"|requirements?|qualifications?|key qualifications|"
        r"what we(?:'|’)re looking for|what we are looking for|"
        r"what you(?:'|’)ll (?:need|bring)|what you bring|who you are|you have|you(?:'|’)ll have|"
        r"about you|ideal candidate|skills(?: and| &)\s*(?:qualifications|requirements)",
        re.IGNORECASE,
    )),
    ("general", re.compile(
        r"(?:technical\s+|core\s+)?skills(?:\s+(?:and|&)\s+(?:experience|technologies|tools))?"
        r"|technologies|tech stack|tools(?:\s+(?:and|&)\s+technologies)?",
        re.IGNORECASE,
    )),
    ("responsibilities", re.compile(
        r"responsibilit\w*|what you(?:'|’)ll do|what you will do|what you(?:'|’)ll be doing|"
        r"your role|the role|day[- ]to[- ]day|in this role|your impact|key duties|duties",
        re.IGNORECASE,
    )),
    ("about", re.compile(
        r"about(?:\s+(?:the\s+(?:role|company|team|position)|us))?|"
        r"who we are|our company|our team|benefits|perks|what we offer|compensation|salary|"
        r"location|why join|equal opportunity|how to apply",
        re.IGNORECASE,
    )),
)
_COUNTED_SECTIONS = {"requirements", "responsibilities", "nice", "general"}
_BULLET_RE = re.compile(r"^(?:[\s•▪◦·*\-–—>]+|\d{1,2}[.)]\s+)")
_INLINE_LABEL_RE = re.compile(r"^(?P<label>[A-Za-z][A-Za-z '’&/-]{1,40}):\s*(?P<rest>\S.*)$")


@dataclass
class Requirement:
    kind: str  # skill | experience | portfolio | education | domain | soft_skill
    label: str
    priority: str
    category: str | None = None
    years: int | None = None


@dataclass
class RequirementLine:
    text: str
    priority: str
    labels: list[str] = field(default_factory=list)

    @property
    def recognized(self) -> bool:
        return bool(self.labels)


@dataclass
class JobRequirements:
    requirements: list[Requirement] = field(default_factory=list)
    lines: list[RequirementLine] = field(default_factory=list)
    role_title: str | None = None
    # "design" when the job is a design role; portfolio and recommendations are judged for that field.
    role_family: str | None = None


def extract_role_title(job_description: str | None) -> str | None:
    """The job title the description is hiring for, e.g. "Product Designer", or None."""
    if not job_description:
        return None
    match = _ROLE_TITLE_RE.search(job_description)
    if not match:
        return None
    role = match.group("role").strip()
    return role if 1 <= len(role.split()) <= 4 else None


def _role_family(role_title: str | None, requirements: list["Requirement"]) -> str | None:
    design_skills = sum(1 for r in requirements if r.kind == "skill" and r.category == DESIGN_SKILL_CATEGORY)
    if (role_title and _DESIGN_ROLE_RE.search(role_title)) or design_skills >= 2:
        return "design"
    return None


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(phrase).replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)


def _compile_catalog(catalog: dict[str, tuple[str, ...]]) -> dict[str, list[re.Pattern[str]]]:
    return {label: [_phrase_pattern(alias) for alias in aliases] for label, aliases in catalog.items()}


_SOFT_PATTERNS = _compile_catalog(SOFT_SKILL_CATALOG)
_DOMAIN_PATTERNS = _compile_catalog(DOMAIN_CATALOG)


def _catalog_hits(text: str, patterns: dict[str, list[re.Pattern[str]]]) -> list[str]:
    return [label for label, items in patterns.items() if any(p.search(text) for p in items)]


def _heading_kind(text: str, *, bulleted: bool = False) -> str | None:
    """Section kind if the line is a heading such as "Required Skills" or "Preferred Skills:"."""
    cleaned = re.sub(r"^[#*_`\s]+|[#*_`\s]+$", "", text.strip())
    has_colon = cleaned.endswith(":")
    stripped = cleaned.rstrip(":").strip()
    stripped = re.sub(r"^[#*_`\s]+|[#*_`\s]+$", "", stripped)
    if not stripped or "," in stripped or len(stripped.split()) > 7 or stripped.endswith((".", "!", "?")) or _INLINE_LABEL_RE.match(stripped):
        return None
    # Parenthetical / short qualified headings (e.g. "Skills (Preferred)", "Additional Bonus Skills")
    # should classify before concrete requirement lines are mistaken for headings.
    has_concrete_item = bool(
        extract_skills(stripped).skills or _EXPERIENCE_RE.search(stripped) or _DEGREE_RE.search(stripped)
    )
    if has_concrete_item and not has_colon:
        return None
    lowered = stripped.casefold()
    if lowered.startswith("about") and not lowered.startswith("about you"):
        return None if bulleted and not has_colon else "about"
    if _NICE_QUALIFIER_RE.search(stripped) and not _MANDATORY_QUALIFIER_RE.search(stripped):
        return "nice"
    for kind, pattern in _HEADING_PATTERNS:
        if bulleted and not has_colon and kind in {"about", "responsibilities"}:
            continue
        if pattern.fullmatch(stripped) or (has_colon and pattern.search(stripped)):
            return kind
        if pattern.match(stripped) and len(stripped.split()) <= 4:
            return kind
    if _MANDATORY_QUALIFIER_RE.search(stripped) and re.search(r"\b(?:skills|qualifications|requirements|experience)\b", stripped, re.IGNORECASE):
        return "requirements"
    return None


def _split_pieces(job_description: str) -> list[tuple[str, bool]]:
    pieces: list[tuple[str, bool]] = []
    for raw_line in job_description.splitlines():
        for raw_part in re.split(r"\s[•▪◦]\s", raw_line):
            is_bulleted = bool(_BULLET_RE.match(raw_part))
            part = _BULLET_RE.sub("", raw_part).strip()
            if not part:
                continue
            # Paragraphs: one piece per sentence, so each requirement keeps its own priority.
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z•])", part):
                sentence = sentence.strip()
                if sentence:
                    pieces.append((sentence, is_bulleted))
    return pieces


def _experience_label(match: re.Match[str]) -> str:
    years = int(match.group("years"))
    field_text = (match.group("field") or "").strip(" -")
    field_text = re.sub(r"^(?:professional|relevant|hands-on|industry|working|proven)\s+", "", field_text, flags=re.I)
    if not field_text and match.group("field_after"):
        field_text = match.group("field_after").strip()
    return f"{years}+ years of {field_text} experience" if field_text else f"{years}+ years of experience"


def _degree_label(match: re.Match[str]) -> str:
    level = match.group("level").casefold()
    if level.startswith("bachelor") or level.replace(" ", "").replace(".", "") in {"btech", "be"}:
        return "Bachelor's degree"
    if level.startswith("master") or level.replace(" ", "").replace(".", "") in {"mtech", "mba"}:
        return "Master's degree"
    if level.replace(".", "") == "phd":
        return "PhD"
    return "Degree"


def _extract_from_line(text: str, priority: str) -> list[Requirement]:
    found: list[Requirement] = []
    skills = extract_skills(text)
    for category, items in skills.skills.items():
        for skill in items:
            found.append(Requirement("skill", skill, priority, category=category))
    for match in _EXPERIENCE_RE.finditer(text):
        found.append(Requirement("experience", _experience_label(match), priority, years=int(match.group("years"))))
    if _PORTFOLIO_RE.search(text):
        found.append(Requirement("portfolio", "Portfolio", priority))
    degree = _DEGREE_RE.search(text)
    if degree:
        found.append(Requirement("education", _degree_label(degree), priority))
    for label in _catalog_hits(text, _DOMAIN_PATTERNS):
        found.append(Requirement("domain", label, priority))
    for label in _catalog_hits(text, _SOFT_PATTERNS):
        found.append(Requirement("soft_skill", label, priority))
    return found


def _resolve_priority(line_section: str, content: str) -> str:
    """Resolve requirement priority without defaulting ambiguous/untitled items to mandatory."""
    if line_section == "nice" or _NICE_CUE_RE.search(content):
        return NICE_TO_HAVE
    if line_section in {"requirements", "responsibilities"} or _MANDATORY_CUE_RE.search(content):
        return MANDATORY
    return UNSPECIFIED


def extract_job_requirements(job_description: str | None) -> JobRequirements:
    """Split a job description into requirement lines and structured requirements with priorities."""
    result = JobRequirements()
    if not job_description or not job_description.strip():
        return result

    by_key: dict[tuple[str, str], Requirement] = {}
    section = "untitled"
    for piece, is_bulleted in _split_pieces(job_description):
        heading = _heading_kind(piece, bulleted=is_bulleted)
        if heading:
            section = heading
            continue

        line_section, content = section, piece
        inline = _INLINE_LABEL_RE.match(piece)
        if inline:
            label = inline.group("label")
            label_kind = _heading_kind(label + ":")
            if label_kind:
                content = inline.group("rest").strip()
                if section == "nice" and not (
                    label_kind == "nice" or (label_kind == "requirements" and _MANDATORY_QUALIFIER_RE.search(label))
                ):
                    line_section = "nice"
                else:
                    line_section = label_kind

        priority = _resolve_priority(line_section, content)
        found = _extract_from_line(content, priority)

        counted = line_section in _COUNTED_SECTIONS or bool(found) or (
            line_section == "untitled" and bool(_REQUIREMENT_CUE_RE.search(content))
        )
        if not counted:
            continue
        result.lines.append(RequirementLine(content[:MAX_LINE_CHARS], priority, [r.label for r in found]))

        for requirement in found:
            key = (requirement.kind, requirement.label.casefold())
            existing = by_key.get(key)
            if existing is None:
                by_key[key] = requirement
                result.requirements.append(requirement)
            elif _PRIORITY_RANK[requirement.priority] > _PRIORITY_RANK[existing.priority]:
                # Higher-specificity requirement mention (mandatory > nice_to_have > unspecified) wins.
                existing.priority = requirement.priority

    result.role_title = extract_role_title(job_description)
    # Only the strongest years-of-experience requirement is kept.
    experience = [r for r in result.requirements if r.kind == "experience"]
    if len(experience) > 1:
        keep = max(experience, key=lambda r: (_PRIORITY_RANK.get(r.priority, 0), r.years or 0))
        result.requirements = [r for r in result.requirements if r.kind != "experience" or r is keep]
    result.role_family = _role_family(result.role_title, result.requirements)
    return result


def _resume_years(resume_text: str) -> int | None:
    years = [int(m.group("years")) for m in _RESUME_YEARS_RE.finditer(resume_text)]
    return max(years) if years else None


def _evaluate_portfolio(item: dict, resume_text: str, resume_skills: dict[str, list[str]], role_family: str | None) -> None:
    match = _PORTFOLIO_RE.search(resume_text)
    if not match:
        item["note"] = "No portfolio link or case studies found in the resume."
        return
    if role_family != "design":
        item["status"] = MET
        item["evidence"] = [match.group(0)]
        return
    # A design role needs a portfolio of design work, not just any portfolio (for example a developer site).
    design_match = _DESIGN_PORTFOLIO_RE.search(resume_text)
    design_skills = resume_skills.get(DESIGN_SKILL_CATEGORY, [])
    if design_match:
        item["status"] = MET
        item["evidence"] = [design_match.group(0)]
    elif len(design_skills) >= MIN_DESIGN_SKILLS_FOR_PORTFOLIO:
        item["status"] = MET
        item["evidence"] = [match.group(0), *design_skills[:3]]
    else:
        item["note"] = (
            "The resume mentions a portfolio, but nothing shows it contains design work (no design case studies, "
            "Behance or Dribbble link, or design skills). A developer portfolio does not show product-design work."
        )


def _evaluate(
    requirement: Requirement,
    resume_text: str,
    resume_skill_lookup: dict[str, str],
    related: dict[str, list[str]],
    resume_skills: dict[str, list[str]] | None = None,
    role_family: str | None = None,
) -> dict:
    item = {
        "label": requirement.label,
        "kind": requirement.kind,
        "category": requirement.category,
        "priority": requirement.priority,
        "status": MISSING,
        "evidence": [],
        "note": None,
    }
    if requirement.kind == "skill":
        if requirement.label.casefold() in resume_skill_lookup:
            item["status"] = MET
            item["evidence"] = [resume_skill_lookup[requirement.label.casefold()]]
        elif related.get(requirement.label):
            item["evidence"] = related[requirement.label]
            item["note"] = f"Related evidence: {', '.join(related[requirement.label])} (not an exact match)."
    elif requirement.kind == "experience":
        stated = _resume_years(resume_text)
        if stated is None:
            item["status"] = UNVERIFIED
            item["note"] = "The resume does not state years of experience, so this cannot be checked automatically."
        elif stated >= (requirement.years or 0):
            item["status"] = MET
            item["evidence"] = [f"Resume states {stated}+ years of experience"]
        else:
            item["note"] = f"Resume states {stated} years of experience."
    elif requirement.kind == "portfolio":
        _evaluate_portfolio(item, resume_text, resume_skills or {}, role_family)
    elif requirement.kind == "education":
        match = _DEGREE_RE.search(resume_text)
        if match:
            item["status"] = MET
            item["evidence"] = [match.group(0)]
        else:
            item["status"] = UNVERIFIED
            item["note"] = "No degree found in the resume text."
    else:
        patterns = (_SOFT_PATTERNS if requirement.kind == "soft_skill" else _DOMAIN_PATTERNS).get(requirement.label, [])
        hit = next((m for p in patterns for m in [p.search(resume_text)] if m), None)
        if hit:
            item["status"] = MET
            item["evidence"] = [hit.group(0)]
        else:
            # Soft skills and domain background are rarely named outright; absence is not proof.
            item["status"] = UNVERIFIED
            item["note"] = "Not mentioned in the resume text; add a concrete example if you have one."
    return item


def _counts(items: list[dict]) -> dict[str, int]:
    return {
        "total": len(items),
        MET: sum(1 for i in items if i["status"] == MET),
        MISSING: sum(1 for i in items if i["status"] == MISSING),
        UNVERIFIED: sum(1 for i in items if i["status"] == UNVERIFIED),
    }


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def evaluate_requirements(
    job_description: str | None,
    resume_text: str | None,
    resume_skills: dict[str, list[str]] | None,
) -> dict:
    """Requirements from the job description, each marked met, missing or unverified against the resume.

    Returns a JSON-ready dict. ``unrecognized_lines`` holds job-description lines that ask for
    something no extractor understood; they are counted so the assessment is never overstated.
    """
    extracted = extract_job_requirements(job_description)
    resume_text = resume_text or ""
    resume_skills = resume_skills or {}
    lookup = {skill.casefold(): skill for items in resume_skills.values() for skill in items}
    missing_skills: dict[str, list[str]] = {}
    for requirement in extracted.requirements:
        if requirement.kind == "skill" and requirement.label.casefold() not in lookup:
            missing_skills.setdefault(requirement.category or "Other", []).append(requirement.label)
    related = find_related_evidence(missing_skills, resume_skills)

    items = [
        _evaluate(r, resume_text, lookup, related, resume_skills, extracted.role_family)
        for r in extracted.requirements
    ]
    items.sort(key=lambda i: -_PRIORITY_RANK.get(i["priority"], 0))  # stable: mandatory, nice_to_have, unspecified

    line_count = len(extracted.lines)
    unrecognized = [line.text for line in extracted.lines if not line.recognized]
    recognized_lines = sum(1 for line in extracted.lines if line.recognized)
    mandatory = [i for i in items if i["priority"] == MANDATORY]
    nice = [i for i in items if i["priority"] == NICE_TO_HAVE]
    unspecified = [i for i in items if i["priority"] == UNSPECIFIED]
    mandatory_counts = _counts(mandatory)
    nice_counts = _counts(nice)
    unspecified_counts = _counts(unspecified)
    total_counts = _counts(items)

    if not items:
        assessment = "none"
        message = "No requirements were recognized in the job description, so the resume could not be checked against it."
    elif len(items) < MIN_REQUIREMENTS_FOR_ASSESSMENT or (
        line_count and recognized_lines / line_count < MIN_RECOGNIZED_LINE_SHARE
    ):
        assessment = "limited"
        message = (
            f"Limited assessment: only {_plural(len(items), 'requirement')} recognized"
            + (f" from {recognized_lines} of {line_count} requirement lines" if line_count else "")
            + ". Scores describe these requirements only, not the whole job description."
        )
    elif unrecognized or mandatory_counts[UNVERIFIED]:
        assessment = "partial"
        parts = []
        if unrecognized:
            parts.append(f"{len(unrecognized)} of {line_count} requirement lines were not recognized")
        if mandatory_counts[UNVERIFIED]:
            parts.append(f"{_plural(mandatory_counts[UNVERIFIED], 'must-have requirement')} cannot be verified from the resume text")
        message = (
            f"Partial assessment: checked {_plural(len(items), 'requirement')} from {recognized_lines} of {line_count} "
            f"recognized lines ({' and '.join(parts)})."
        )
    else:
        assessment = "comprehensive"
        message = (
            f"All {line_count} requirement lines were recognized "
            f"({_plural(len(items), 'requirement')} checked against the resume)."
        )

    return {
        "items": items,
        "summary": {
            MANDATORY: mandatory_counts,
            NICE_TO_HAVE: nice_counts,
            UNSPECIFIED: unspecified_counts,
            "total": total_counts,
        },
        "line_count": line_count,
        "recognized_line_count": recognized_lines,
        "unrecognized_lines": unrecognized,
        "assessment": assessment,
        "assessment_message": message,
        "role_title": extracted.role_title,
        "role_family": extracted.role_family,
    }


def requirement_gaps(requirements: dict | None) -> dict[str, list[str]]:
    """Labels of missing and unverified requirements by priority, for the recommendation prompt."""
    gaps = {"missing_mandatory": [], "missing_nice_to_have": [], "unverified_mandatory": []}
    for item in (requirements or {}).get("items", []):
        if item["status"] == MISSING:
            key = "missing_mandatory" if item["priority"] == MANDATORY else "missing_nice_to_have"
            gaps[key].append(item["label"])
        elif item["status"] == UNVERIFIED and item["priority"] == MANDATORY:
            gaps["unverified_mandatory"].append(item["label"])
    return gaps
