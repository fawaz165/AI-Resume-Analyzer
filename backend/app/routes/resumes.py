from pydantic import BaseModel, Field
from fastapi import APIRouter, File, HTTPException, UploadFile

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
    message: str = "Resume text extracted successfully."


@router.post("/parse", response_model=ResumeParseResponse, summary="Extract text and technical skills from a PDF resume")
async def parse_resume(file: UploadFile = File(...)) -> ResumeParseResponse:
    try:
        parsed = await parse_resume_pdf(file)
        extracted_skills = extract_skills(parsed.extracted_text)
        return ResumeParseResponse(
            filename=parsed.filename,
            total_pages=parsed.total_pages,
            character_count=parsed.character_count,
            extracted_text=parsed.extracted_text,
            skills=extracted_skills.skills,
            skill_count=extracted_skills.skill_count,
        )
    except ResumeParseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        await file.close()
