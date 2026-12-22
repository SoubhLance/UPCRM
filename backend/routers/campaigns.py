from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from database import get_db
from models import Campaign, CampaignEvent, Customer
from schemas import CampaignSchema, CampaignCreateSchema
import services.campaign_service as campaign_service
import services.analytics_service as analytics_service
from dependencies import require_admin
from services.segmentation_service import EmptyAudienceError, UnknownSegmentError
from typing import Optional
import re

router = APIRouter(tags=["Campaigns"])

@router.get("/campaigns")
def get_campaigns(
    search: Optional[str] = None,
    channel: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db)
):
    query = db.query(Campaign)
    if search:
        query = query.filter(Campaign.campaign_name.ilike(f"%{search}%"))
    if channel:
        query = query.filter(func.lower(Campaign.channel) == channel.lower())
    if status:
        query = query.filter(Campaign.status == status)
        
    return analytics_service.get_campaigns_analytics(db, query.order_by(Campaign.created_at.desc()))

@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    analytics = analytics_service.get_campaign_analytics(db, campaign_id)
    if "error" in analytics:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=analytics["error"]
        )
    return analytics

@router.post("/campaign/create", response_model=CampaignSchema, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_campaign(body: CampaignCreateSchema, db: Session = Depends(get_db)):
    try:
        campaign = campaign_service.create_and_launch_campaign(
            db=db,
            campaign_name=body.campaign_name,
            segment=body.segment,
            channel=body.channel,
            message=body.message
        )
        return campaign
    except (UnknownSegmentError, EmptyAudienceError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post("/campaigns/{campaign_id}/launch", response_model=CampaignSchema, dependencies=[Depends(require_admin)])
def launch_campaign(campaign_id: int, db: Session = Depends(get_db)):
    """Launch a draft, for example one the copilot made. Only a person can do this."""
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    try:
        launched = campaign_service.launch_draft(db, campaign)
    except (UnknownSegmentError, EmptyAudienceError) as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    if not launched:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a draft campaign can be launched")
    return campaign

@router.get("/campaign-events")
def get_campaign_events(
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    query = db.query(CampaignEvent).options(joinedload(CampaignEvent.customer), joinedload(CampaignEvent.campaign))
    
    if search:
        # Join Customer and Campaign to search by customer name, campaign name, status, or channel
        query = query.join(Customer).join(Campaign).filter(
            Customer.name.ilike(f"%{search}%") |
            Campaign.campaign_name.ilike(f"%{search}%") |
            CampaignEvent.channel.ilike(f"%{search}%") |
            CampaignEvent.status.ilike(f"%{search}%")
        )
        
    events = query.order_by(CampaignEvent.event_time.desc()).offset(offset).limit(limit).all()
    
    results = []
    for e in events:
        customer_name = e.customer.name if e.customer else f"Customer #{e.customer_id}"
        message = e.campaign.message if e.campaign else ""
        
        # Determine offer code from campaign message
        offer_code = "N/A"
        if message:
            match = re.search(r'(\d+%)', message)
            if match:
                offer_code = f"SAVE{match.group(1).replace('%', '')}"
            elif "miss" in message.lower():
                offer_code = "MISSYOU"
            else:
                offer_code = "UPCRM10"
                
        template_name = f"{e.campaign.campaign_name} Template" if e.campaign else f"Template {e.channel.upper()}"
        
        results.append({
            "event_id": e.event_id,
            "campaign_id": e.campaign_id,
            "customer_id": e.customer_id,
            "channel": e.channel,
            "status": e.status,
            "event_time": e.event_time.isoformat() if e.event_time else None,
            "message": message,
            "offer_code": offer_code,
            "template_name": template_name,
            "customer_name": customer_name
        })
    return results
