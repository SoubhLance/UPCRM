from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from agent import copilot, runs
from dependencies import require_admin
from routers.winback import DryRunRoute, PlanCard, WithDryRun, no_churn_data
from schemas import ChatMessage
from services.ai_agent import CopilotNotConfigured, CopilotUnavailable
from services.auth_service import User

router = APIRouter(tags=["AI Copilot"], route_class=DryRunRoute)


class ChatAnswer(WithDryRun):
    chat_id: str  # send it with the next message, so the copilot remembers this chat
    text: str  # simple Markdown: bold, lists and tables
    plan: Optional[PlanCard] = None


@router.post("/chat", response_model=ChatAnswer)
def chat(body: ChatMessage, admin: User = Depends(require_admin)):
    """Ask the copilot. It can look things up and prepare a plan, but never start, approve or send."""
    try:
        return copilot.chat(body.message, body.chat_id, runs.admin_id(admin.email))
    except CopilotNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except CopilotUnavailable as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))
    except (OSError, ValueError) as e:
        raise no_churn_data(e)
