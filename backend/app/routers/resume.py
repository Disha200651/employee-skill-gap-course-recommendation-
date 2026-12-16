"""Resume upload and paste parsing endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from ..auth import get_current_user
from ..ml.normalizer import SkillNormalizer
from ..ml.resume_parser import (
    MAX_RESUME_BYTES,
    ResumeParseError,
    extract_text_from_file,
    parse_resume_text,
)
from ..models import User
from ..schemas import ResumeParseOut

router = APIRouter(prefix="/resume", tags=["resume"])
normalizer = SkillNormalizer()


@router.post("/parse", response_model=ResumeParseOut)
async def parse_resume(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    _current_user: User = Depends(get_current_user),
) -> dict:
    source_name = "pasted text"
    extracted = ""
    try:
        if file is not None and file.filename:
            source_name = file.filename
            content = await file.read(MAX_RESUME_BYTES + 1)
            extracted = extract_text_from_file(file.filename, content)
        elif text is not None and text.strip():
            extracted = text
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Attach a resume file or paste resume text.",
            )
        return parse_resume_text(extracted, normalizer, source_name=source_name)
    except ResumeParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
