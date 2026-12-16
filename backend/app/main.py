from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from .config import settings
from .database import Base, SessionLocal, engine
from .ml.normalizer import sync_custom_skills
from .models import CustomSkill
from .routers import (
    admin,
    auth,
    courses,
    datasets,
    employees,
    evaluation,
    gap,
    hr,
    job_match,
    manager,
    ml,
    resume,
    roles,
    simulator,
    trends,
    verification,
)
from .seed_data import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)
        custom_rows = db.scalars(select(CustomSkill).order_by(CustomSkill.id)).all()
        sync_custom_skills(
            [
                {
                    "id": row.skill_id,
                    "name": row.name,
                    "category": row.category,
                    "domain": row.domain,
                    "aliases": list(row.aliases_json or []),
                    "prerequisite_skill_ids": [],
                }
                for row in custom_rows
            ]
        )
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Employee skill gap analysis and content-based course recommendations.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(employees.router, prefix=API_PREFIX)
app.include_router(roles.router, prefix=API_PREFIX)
app.include_router(courses.router, prefix=API_PREFIX)
app.include_router(gap.router, prefix=API_PREFIX)
app.include_router(resume.router, prefix=API_PREFIX)
app.include_router(trends.router, prefix=API_PREFIX)
app.include_router(datasets.router, prefix=API_PREFIX)
app.include_router(evaluation.router, prefix=API_PREFIX)
app.include_router(verification.router, prefix=API_PREFIX)
app.include_router(manager.router, prefix=API_PREFIX)
app.include_router(hr.router, prefix=API_PREFIX)
app.include_router(admin.router, prefix=API_PREFIX)
app.include_router(simulator.router, prefix=API_PREFIX)
app.include_router(job_match.router, prefix=API_PREFIX)
app.include_router(ml.router, prefix=API_PREFIX)


@app.get("/api/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "version": settings.app_version}


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/api/health",
    }
