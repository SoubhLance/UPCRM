from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database import get_db
from dependencies import require_admin
from schemas import ChatMessage
from services.ai_agent import CopilotNotConfigured, CopilotUnavailable, run_agent

router = APIRouter(tags=["AI Copilot"])

@router.post("/chat", dependencies=[Depends(require_admin)])
async def chat(body: ChatMessage, db: Session = Depends(get_db)):
    try:
        result = await run_agent(body.message, db)
    except CopilotNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except CopilotUnavailable as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))
    return {"response": result}
