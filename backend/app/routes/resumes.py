from pydantic import BaseModel, Field
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.job_matcher import match_resume_to_job
from app.services.resume_parser import ResumeParseError, parse_resume_pdf
from app.services.skill_extractor import extract_skills

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


class ResumeParseResponse(BaseModel):
    success: bool = True
    filename: str
    total_pages: int
    character_count: int
    extracted_text: str
    skills: dict[str, list[str]] = Field(default_factory=dict)
    skill_count: int = 0
    match_score: float | None = None
    matched_skills: dict[str, list[str]] = Field(default_factory=dict)
    missing_skills: dict[str, list[str]] = Field(default_factory=dict)
    matched_skill_count: int = 0
    missing_skill_count: int = 0
    job_skills: dict[str, list[str]] = Field(default_factory=dict)
    job_skill_count: int = 0
    message: str = "Resume text extracted successfully."


@router.post(
    "/parse",
    response_model=ResumeParseResponse,
    summary="Extract text, technical skills, and optional job match from a PDF resume",
)
async def parse_resume(
    file: UploadFile = File(...),
    job_description: str | None = Form(default=None),
) -> ResumeParseResponse:
    try:
        parsed = await parse_resume_pdf(file)
        extracted_skills = extract_skills(parsed.extracted_text)
        job_match = match_resume_to_job(extracted_skills.skills, job_description)
        return ResumeParseResponse(
            filename=parsed.filename,
            total_pages=parsed.total_pages,
            character_count=parsed.character_count,
            extracted_text=parsed.extracted_text,
            skills=extracted_skills.skills,
            skill_count=extracted_skills.skill_count,
            match_score=job_match.match_score,
            matched_skills=job_match.matched_skills,
            missing_skills=job_match.missing_skills,
            matched_skill_count=job_match.matched_skill_count,
            missing_skill_count=job_match.missing_skill_count,
            job_skills=job_match.job_skills,
            job_skill_count=job_match.job_skill_count,
        )
    except ResumeParseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        await file.close()
