"""Resume text extraction and canonical skill detection.

Supports plain text, PDF (optional ``pypdf``), and DOCX (optional
``python-docx``). Optional parsers are imported lazily so the app still runs
without them and returns a clear, actionable error for binary files.
"""

from __future__ import annotations

import io
import re
from typing import Any

from .normalizer import SkillNormalizer, proficiency_label

MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_RESUME_CHARS = 200_000

# Short or ambiguous aliases that create false positives in free-form resumes.
SKIP_ALIASES = {
    "rest",
    "node",
    "express",
    "spring",
    "torch",
    "next",
    "sh",
    "tf",
    "np",
    "ml",
    "dl",
    "js",
    "ts",
    "py",
    "caching",
    "logging",
    "containers",
    "normalization",
    "dashboards",
    "visualization",
    "model deployment",
    "feature extraction",
    "feature selection",
}
SAFE_SHORT_ALIASES = {"sql", "aws", "gcp", "nlp", "jwt", "k8s", "css", "git", "api"}
STRONG_CUES = re.compile(
    r"\b(expert|advanced|strong|proficient|extensive|deep|led|architected|owned|specialist)\b",
    re.IGNORECASE,
)
WEAK_CUES = re.compile(
    r"\b(basic|beginner|familiar|coursework|exposure|learning|academic|introductory)\b",
    re.IGNORECASE,
)
EXPERIENCE_SECTION = re.compile(
    r"^\s*(?:work\s+|professional\s+|relevant\s+)?(?:experience|employment(?:\s+history)?|work\s+history|career\s+history)\s*:?\s*$",
    re.IGNORECASE,
)
SECTION_HEADING = re.compile(
    r"^\s*(?:education|academic\s+background|projects?|skills?|technical\s+skills?|certifications?|awards?|summary|profile|objective|languages?|interests?|publications?)\s*:?\s*$",
    re.IGNORECASE,
)
MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE_RANGE = re.compile(
    rf"(?:{MONTHS}\.?\s+)?((?:19|20)\d{{2}})\s*(?:-|–|—|to)\s*(?:present|current|now|(?:{MONTHS}\.?\s+)?((?:19|20)\d{{2}}))",
    re.IGNORECASE,
)
DEGREE_PATTERN = re.compile(
    r"\b(?:B\.?\s?Tech|B\.?\s?E\.?|B\.?\s?Sc\.?|B\.?\s?Com\.?|B\.?\s?A\.?|BBA|BCA|"
    r"M\.?\s?Tech|M\.?\s?E\.?|M\.?\s?Sc\.?|M\.?\s?Com\.?|M\.?\s?A\.?|MBA|MCA|"
    r"Ph\.?\s?D\.?|Doctorate|Bachelor(?:'s)?(?:\s+of|\s+in)?|Master(?:'s)?(?:\s+of|\s+in)?|Diploma\s+in)\b[^\n,;|]{0,80}",
    re.IGNORECASE,
)
EXPLICIT_YEARS = re.compile(
    r"(\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b(?:\s+of)?\s*"
    r"(?:relevant\s+|professional\s+|industry\s+|hands[- ]on\s+|work\s+|full[- ]time\s+|total\s+)?"
    r"(?:experience|exp\b)",
    re.IGNORECASE,
)
EXPERIENCE_LABEL_YEARS = re.compile(
    r"(?:experience|exp)\s*[:\-–]\s*(\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)",
    re.IGNORECASE,
)
EXPLICIT_SKILL_LINE = re.compile(
    r"(?:^|[\n.!?]\s+)\s*(?:technical\s+|core\s+|key\s+)?skills?\s*[:\-–]\s*([^\n]+)",
    re.IGNORECASE | re.MULTILINE,
)


class ResumeParseError(Exception):
    """Clear, user-facing resume parsing error."""


def _read_pdf(content: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:
        raise ResumeParseError(
            "PDF parsing is unavailable on this server. Install the optional 'pypdf' package or paste your resume text."
        ) from exc
    try:
        reader = PdfReader(io.BytesIO(content))
        if getattr(reader, "is_encrypted", False):
            raise ResumeParseError("This PDF is password-protected. Remove the password or paste your resume text.")
        pages: list[str] = []
        for page in reader.pages[:20]:
            pages.append(page.extract_text() or "")
        text = "\n".join(pages).strip()
    except ResumeParseError:
        raise
    except Exception as exc:
        raise ResumeParseError("Could not read this PDF. Upload a text-based PDF or paste your resume text.") from exc
    if not text:
        raise ResumeParseError("No selectable text found in this PDF. Upload a text-based PDF or paste your resume text.")
    return text


def _read_docx(content: bytes) -> str:
    try:
        from docx import Document  # type: ignore
    except ImportError as exc:
        raise ResumeParseError(
            "DOCX parsing is unavailable on this server. Install the optional 'python-docx' package or paste your resume text."
        ) from exc
    try:
        document = Document(io.BytesIO(content))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text and paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        text = "\n".join(parts).strip()
    except Exception as exc:
        raise ResumeParseError("Could not read this DOCX file. Re-save it as .docx or paste your resume text.") from exc
    if not text:
        raise ResumeParseError("No text found in this DOCX file. Paste your resume text instead.")
    return text


def extract_text_from_file(filename: str, content: bytes) -> str:
    """Extract plain text from an uploaded resume file."""
    name = (filename or "").strip()
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not suffix:
        raise ResumeParseError("File needs a .pdf, .docx, or .txt extension.")
    if len(content) > MAX_RESUME_BYTES:
        raise ResumeParseError("Resume file is larger than the 5 MB limit.")
    if not content:
        raise ResumeParseError("The uploaded file is empty.")
    if suffix == "txt":
        for encoding in ("utf-8-sig", "utf-16", "latin-1"):
            try:
                text = content.decode(encoding).strip()
                if text:
                    return text
            except UnicodeDecodeError:
                continue
        raise ResumeParseError("Text file could not be decoded. Save it as UTF-8 and try again.")
    if suffix == "pdf":
        if not content.lstrip().startswith(b"%PDF"):
            raise ResumeParseError("This file does not look like a valid PDF. Re-export it and try again.")
        return _read_pdf(content)
    if suffix == "docx":
        if not content.lstrip().startswith(b"PK"):
            raise ResumeParseError("This file does not look like a valid DOCX. Re-save it and try again.")
        return _read_docx(content)
    if suffix == "doc":
        raise ResumeParseError("Legacy .doc files are not supported. Save as .docx or .pdf, or paste your resume text.")
    raise ResumeParseError("Unsupported file type. Upload a .pdf, .docx, or .txt file, or paste resume text.")


def _alias_pattern(label: str) -> re.Pattern[str] | None:
    cleaned = label.strip()
    if not cleaned:
        return None
    alnum = re.sub(r"[^A-Za-z0-9]", "", cleaned).lower()
    if alnum in SKIP_ALIASES:
        return None
    if len(alnum) <= 3 and alnum not in SAFE_SHORT_ALIASES:
        return None
    escaped = re.escape(cleaned).replace(r"\ ", r"[\s\-]+")
    prefix = r"(?<![A-Za-z0-9])" if re.match(r"[A-Za-z0-9]", cleaned) else ""
    suffix = r"(?![A-Za-z0-9])" if re.search(r"[A-Za-z0-9]$", cleaned) else ""
    try:
        return re.compile(f"{prefix}{escaped}{suffix}", re.IGNORECASE)
    except re.error:
        return None


def _skill_patterns(normalizer: SkillNormalizer) -> list[tuple[re.Pattern[str], str]]:
    patterns: list[tuple[re.Pattern[str], str]] = []
    for skill_id, skill in normalizer.skills.items():
        labels = [skill["name"], *skill.get("aliases", [])]
        seen: set[str] = set()
        for label in sorted(labels, key=len, reverse=True):
            key = label.lower()
            if key in seen:
                continue
            seen.add(key)
            pattern = _alias_pattern(label)
            if pattern is not None:
                patterns.append((pattern, skill_id))
    return patterns


def _extract_years(text: str) -> float | None:
    explicit: list[float] = []
    for match in EXPLICIT_YEARS.finditer(text):
        value = float(match.group(1))
        if 0 <= value <= 60:
            explicit.append(value)
    for match in EXPERIENCE_LABEL_YEARS.finditer(text):
        value = float(match.group(1))
        if 0 <= value <= 60:
            explicit.append(value)
    if explicit:
        return round(max(explicit), 1)

    lines = text.splitlines()
    in_experience = not any(EXPERIENCE_SECTION.match(line) for line in lines)
    total_years = 0.0
    found_range = False
    for line in lines:
        if EXPERIENCE_SECTION.match(line):
            in_experience = True
            continue
        if not in_experience and SECTION_HEADING.match(line):
            continue
        if in_experience and SECTION_HEADING.match(line):
            break
        if not in_experience:
            continue
        for match in DATE_RANGE.finditer(line):
            start = int(match.group(1))
            end_text = (match.group(2) or "").strip()
            end = 2026 if not end_text else int(end_text)
            if start > end or start < 1970:
                continue
            span = end - start
            if 0 < span <= 20:
                total_years += span
                found_range = True
    if found_range:
        return round(min(total_years, 45.0), 1)
    return None


def _explicit_skill_tokens(text: str, normalizer: SkillNormalizer) -> list[tuple[str, str, float | None]]:
    """Read compact lists on 'Skills: py, k8s, ci/cd:3' lines, including short aliases."""
    found: list[tuple[str, str, float | None]] = []
    seen: set[str] = set()
    for match in EXPLICIT_SKILL_LINE.finditer(text):
        for token in re.split(r"[,;|]+", match.group(1)):
            token = token.strip()
            if not token:
                continue
            name_part, level_part = normalizer._split_level(token)
            if not name_part:
                continue
            skill_id, _method, _score = normalizer.normalize_name(name_part)
            if not skill_id or skill_id in seen:
                continue
            from .normalizer import parse_proficiency

            seen.add(skill_id)
            level = parse_proficiency(level_part) if level_part is not None else None
            found.append((skill_id, token, level))
    return found


def _extract_qualifications(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        for match in DEGREE_PATTERN.finditer(line):
            snippet = re.sub(r"\s+", " ", match.group(0)).strip(" ,;|-")
            if len(snippet) < 2:
                continue
            if snippet not in found:
                found.append(snippet)
            if len(found) >= 4:
                return found
    return found


def parse_resume_text(text: str, normalizer: SkillNormalizer, source_name: str = "pasted text") -> dict[str, Any]:
    """Extract canonical skills, experience years, and qualifications from resume text."""
    normalized = re.sub(r"\r\n?", "\n", str(text or ""))
    if not normalized.strip():
        raise ResumeParseError("Resume text is empty. Upload a file or paste resume text.")
    if len(normalized) > MAX_RESUME_CHARS:
        raise ResumeParseError("Resume text is too long. Keep it under 200,000 characters.")

    years = _extract_years(normalized)
    qualifications = _extract_qualifications(normalized)

    patterns = _skill_patterns(normalizer)
    mentions: dict[str, list[re.Match[str]]] = {}
    for pattern, skill_id in patterns:
        matches = list(pattern.finditer(normalized))
        if matches:
            mentions.setdefault(skill_id, []).extend(matches)

    skills: list[dict[str, Any]] = []
    strength_rank = 0.0
    for skill_id, matches in mentions.items():
        skill = normalizer.get_skill(skill_id)
        matches.sort(key=lambda match: match.start())
        contexts = [
            normalized[max(0, match.start() - 70) : min(len(normalized), match.end() + 70)]
            for match in matches[:4]
        ]
        combined_context = " ".join(contexts)
        if STRONG_CUES.search(combined_context):
            strength_rank = 4.0
        elif WEAK_CUES.search(combined_context):
            strength_rank = 2.0
        else:
            strength_rank = 3.0
        # Adjust default proficiency using total estimated experience.
        proficiency = strength_rank
        if strength_rank == 3.0 and years is not None:
            if years >= 6:
                proficiency = 3.5
            elif years < 1.5:
                proficiency = 2.5
        if strength_rank in {2.0, 4.0}:
            proficiency = strength_rank
        if years is not None and years < 1 and strength_rank == 4.0:
            proficiency = 3.0
        proficiency = round(max(1.0, min(5.0, proficiency)) * 2) / 2
        skills.append(
            {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "proficiency": proficiency,
                "normalized_proficiency": round(proficiency / 5.0, 4),
                "proficiency_level": proficiency_label(proficiency),
                "raw": matches[0].group(0),
                "match_method": "resume_alias",
                "match_score": 100.0,
                "evidence_score": round(min(1.0, len(matches) / 4.0), 2),
            }
        )

    found_ids = {item["skill_id"] for item in skills}
    for skill_id, token, explicit_level in _explicit_skill_tokens(normalized, normalizer):
        if skill_id in found_ids:
            continue
        skill = normalizer.get_skill(skill_id)
        if explicit_level is not None:
            proficiency = float(explicit_level)
        elif years is not None and years >= 6:
            proficiency = 3.5
        elif years is not None and years < 1.5:
            proficiency = 2.5
        else:
            proficiency = 3.0
        proficiency = round(max(1.0, min(5.0, proficiency)) * 2) / 2
        skills.append(
            {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "proficiency": proficiency,
                "normalized_proficiency": round(proficiency / 5.0, 4),
                "proficiency_level": proficiency_label(proficiency),
                "raw": token,
                "match_method": "resume_exact",
                "match_score": 100.0,
                "evidence_score": 0.25,
            }
        )
        found_ids.add(skill_id)

    skills.sort(key=lambda item: (-item["proficiency"], -item["evidence_score"], item["name"]))
    warnings: list[str] = []
    if not skills:
        warnings.append("No known technical skills found. Add skills manually or use a more detailed resume.")
    if years is None:
        warnings.append("Years of experience were not detected. Enter them manually.")
    if not qualifications:
        warnings.append("No degree or qualification was detected. Enter it manually.")

    return {
        "source_name": source_name,
        "skills": skills,
        "unmatched_skills": [],
        "years_experience": years,
        "qualifications": qualifications,
        "warnings": warnings,
        "text_length": len(normalized),
    }
