from uuid import UUID

from fastapi import APIRouter, Response

from app.core.dependencies import CurrentUser, DB
from app.models import Project
from app.repositories import projects
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["Projects"])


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
    db.delete(projects.get_owned(db, user.id, project_id, for_update=True))
    db.commit()
    return Response(status_code=204)
