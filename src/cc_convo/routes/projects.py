"""Project API routes."""

from datetime import datetime

from fastapi import APIRouter

from ..database import db
from ..models import Project, ProjectList

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=ProjectList)
async def list_projects() -> ProjectList:
    """Get all projects with conversation counts and last activity."""
    rows = await db.get_all_projects()

    projects = []
    for row in rows:
        projects.append(
            Project(
                id=row["id"],
                directory_name=row["directory_name"],
                display_name=row["display_name"],
                first_seen_at=(
                    datetime.fromisoformat(row["first_seen_at"])
                    if row.get("first_seen_at")
                    else None
                ),
                conversation_count=row.get("conversation_count", 0) or 0,
                last_activity=(
                    datetime.fromisoformat(row["last_activity"])
                    if row.get("last_activity")
                    else None
                ),
                summary=row.get("summary"),
            )
        )

    return ProjectList(projects=projects)
