"""Action routes for scanning and summarization."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from ..database import db
from ..models import DeleteResult, ScanResult, SummaryRequest, SummaryResult
from ..services.agent import AgentService
from ..services.scanner import ScannerService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["actions"])
scanner = ScannerService()
agent = AgentService()


@router.post("/scan", response_model=ScanResult)
async def trigger_scan(force: bool = False) -> ScanResult:
    """Trigger a rescan of the conversations directory.

    If force=True, clears all file hashes first to force re-processing.
    Also generates summaries for projects that don't have them yet.
    """
    if force:
        await db.clear_all_hashes()

    # Run the conversation scan
    result = await scanner.scan()

    # Generate summaries for projects without them
    projects_summarized = 0
    projects_without_summary = await db.get_projects_without_summary()

    for project in projects_without_summary:
        try:
            # Decode directory name to original path
            original_path = scanner.decode_directory_to_path(project["directory_name"])
            if not original_path:
                continue

            # Find readme/documentation file
            readme_content = scanner.find_project_readme(original_path)
            if not readme_content:
                continue

            # Generate summary
            summary = await agent.generate_project_summary(readme_content)
            if summary:
                await db.update_project_summary(project["id"], summary)
                projects_summarized += 1
        except Exception as e:
            logger.warning(f"Failed to summarize project {project['directory_name']}: {e}")
            continue

    # Return result with projects_summarized count
    return ScanResult(
        projects_found=result.projects_found,
        projects_summarized=projects_summarized,
        conversations_found=result.conversations_found,
        conversations_new=result.conversations_new,
        conversations_updated=result.conversations_updated,
        conversations_unchanged=result.conversations_unchanged,
        conversations_deleted=result.conversations_deleted,
        duration_ms=result.duration_ms,
    )


@router.post("/conversation/{conversation_id}/summarise", response_model=SummaryResult)
async def generate_summary(
    conversation_id: int,
    request: SummaryRequest | None = None,
) -> SummaryResult:
    """Generate or regenerate a summary for a conversation."""
    row = await db.get_conversation(conversation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Check if summary exists and force isn't set
    force = request.force if request else False
    if row.get("summary") and not force:
        return SummaryResult(
            conversation_id=conversation_id,
            summary=row["summary"],
            generated_at=datetime.fromisoformat(row["summary_generated_at"]),
        )

    # Load conversation messages
    messages = scanner.load_conversation_messages(row["file_path"])
    if not messages:
        raise HTTPException(status_code=400, detail="Conversation has no messages")

    # Generate summary using Agent SDK
    try:
        summary = await agent.generate_summary(messages)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate summary: {str(e)}")

    # Save summary
    await db.update_summary(conversation_id, summary)

    return SummaryResult(
        conversation_id=conversation_id,
        summary=summary,
        generated_at=datetime.now(timezone.utc),
    )


@router.delete("/conversation/{conversation_id}", response_model=DeleteResult)
async def delete_conversation(conversation_id: int) -> DeleteResult:
    """Delete a conversation and ignore its path to prevent re-scanning."""
    # Delete the conversation and get its file path
    file_path = await db.delete_conversation(conversation_id)
    if not file_path:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Add to ignored paths so it won't be rescanned
    await db.ignore_path(file_path)

    return DeleteResult(
        conversation_id=conversation_id,
        deleted=True,
        ignored=True,
    )
