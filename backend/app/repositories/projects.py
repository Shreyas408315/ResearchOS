from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Project


def owned_projects(owner_id: UUID):
    return select(Project).where(Project.owner_id == owner_id)


def list_owned(db: Session, owner_id: UUID):
    return db.scalars(
        owned_projects(owner_id).order_by(Project.updated_at.desc(), Project.id)
    ).all()


def get_owned(
    db: Session, owner_id: UUID, project_id: UUID, *, for_update: bool = False
) -> Project:
    query = owned_projects(owner_id).where(Project.id == project_id)
    if for_update:
        query = query.with_for_update()
    project = db.scalar(query)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project
