import logging
from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.core.dependencies import CurrentUser, DB
from app.core.config import settings
from app.models import Project, ResearchDocument
from app.repositories import projects
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.services.research_storage import document_path, remove_pdf

router = APIRouter(prefix="/projects", tags=["Projects"])
logger = logging.getLogger("uvicorn.error.researchos.research")


@router.get("", response_model=list[ProjectRead])
def list_projects(user: CurrentUser, db: DB):
    return projects.list_owned(db, user.id)


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(data: ProjectCreate, user: CurrentUser, db: DB):
    project = Project(**data.model_dump(), owner_id=user.id)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectRead)
def read_project(project_id: UUID, user: CurrentUser, db: DB):
    return projects.get_owned(db, user.id, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(project_id: UUID, data: ProjectUpdate, user: CurrentUser, db: DB):
    project = projects.get_owned(db, user.id, project_id, for_update=True)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: UUID, user: CurrentUser, db: DB):
    project = projects.get_owned(db, user.id, project_id, for_update=True)
    document_ids = db.scalars(select(ResearchDocument.id)
                              .where(ResearchDocument.project_id == project_id)).all()
    db.delete(project)
    db.commit()
    for document_id in document_ids:
        try:
            remove_pdf(document_path(settings().research_storage_dir, project_id, document_id))
        except OSError:
            logger.warning("research_pdf_cleanup_failed")
    return Response(status_code=204)
