import asyncio
import logging
import re
import threading
from datetime import datetime

from sqlalchemy.orm import Session

import services.channel_client as channel_client
import services.segmentation_service as seg_service
from config import env
from database import SessionLocal
from models import Campaign, CampaignEvent, CampaignTarget, Customer
from services.email_service import send_email
from services.segmentation_service import AudienceFilters, EmptyAudienceError

logger = logging.getLogger(__name__)

MAX_AUDIENCE = 100  # Limit per campaign for safety
CHANNELS = ("whatsapp", "sms", "email")


def find_audience(db: Session, filters: AudienceFilters) -> list[int]:
    """Customer IDs for these filters. Raises an error instead of returning nobody."""
    query = seg_service.apply_filters(db, db.query(Customer.customer_id), filters)
    ids = [row[0] for row in query.order_by(Customer.customer_id).limit(MAX_AUDIENCE)]
    if not ids:
        raise EmptyAudienceError("No customers match this audience")
    return ids


def personalize(message: str, customer: Customer) -> str:
    return (
        message.replace("{name}", customer.name or "Customer")
        .replace("{favorite_category}", customer.favorite_category or "our products")
        .replace("{days_since_last_order}", str(customer.days_since_last_order or 0))
    )


async def dispatch_campaign_async(campaign_id: int, customer_ids: list, channel: str, message: str) -> bool:
    """
    Sends all messages of a campaign on a single event loop, which prevents
    lock problems in SQLite. Returns True if at least one message was delivered.
    """
    messages = []
    with SessionLocal() as db:
        for customer in db.query(Customer).filter(Customer.customer_id.in_(customer_ids)):
            # Determine communication channel
            comm_channel = (channel or "auto").strip().lower()
            if comm_channel == "auto":
                comm_channel = (customer.channel_preference or "email").lower()
            if comm_channel not in CHANNELS:
                comm_channel = "email"

            recipient = customer.email_addr
            if comm_channel in ("whatsapp", "sms"):
                recipient = customer.phone or customer.email_addr
            messages.append((customer.customer_id, comm_channel, recipient, personalize(message, customer)))

    async def send_one(customer_id, comm_channel, recipient, text) -> bool:
        def on_status(status):
            with SessionLocal() as db:
                log_receipt_callback(db, campaign_id, customer_id, comm_channel, status)

        return await channel_client.send_message(recipient, text, on_status)

    results = await asyncio.gather(*(send_one(*m) for m in messages), return_exceptions=True)
    errors = [r for r in results if isinstance(r, BaseException)]
    if errors:
        logger.error("Campaign %s: %d messages stopped (%s)", campaign_id, len(errors), type(errors[0]).__name__)
    return any(result is True for result in results)


def run_campaign_dispatch_in_background(campaign_id: int, customer_ids: list, channel: str, message: str):
    """
    Target function for the background thread. Always leaves a final status:
    completed if at least one message was delivered, otherwise failed.
    """
    final_status = "failed"
    try:
        if asyncio.run(dispatch_campaign_async(campaign_id, customer_ids, channel, message)):
            final_status = "completed"
    except Exception as error:
        logger.error("Campaign %s stopped: %s", campaign_id, type(error).__name__)
    finally:
        with SessionLocal() as db:
            db.query(Campaign).filter(Campaign.campaign_id == campaign_id).update({"status": final_status})
            db.commit()
        logger.info("Campaign %s %s", campaign_id, final_status)

    try:
        send_summary_email(campaign_id, len(customer_ids))
    except Exception as error:
        logger.error("Campaign %s: summary email problem (%s)", campaign_id, type(error).__name__)


def send_summary_email(campaign_id: int, targeted: int):
    """Send one summary to CAMPAIGN_SUMMARY_EMAIL, if it is set."""
    receiver = env("CAMPAIGN_SUMMARY_EMAIL")
    if not receiver:
        return
    with SessionLocal() as db:
        camp = db.get(Campaign, campaign_id)
        offer = re.search(r"\d+%", camp.message or "")
        body = f"""Hello,

A UPCRM campaign has ended with the status: {camp.status}.

Campaign: {camp.campaign_name}
Segment: {camp.segment}
Offer: {offer.group(0) + " OFF" if offer else "N/A"}

Customers targeted: {targeted}
Delivered: {camp.delivered_count}
Opened: {camp.opened_count}
Clicked: {camp.clicked_count}
Failed: {camp.failed_count}

Regards,
UPCRM Team"""
        subject = f"UPCRM | Campaign {camp.status}"
    send_email(receiver=receiver, subject=subject, body=body)


def start_dispatch(campaign: Campaign, customer_ids: list):
    """Spawn a single background worker thread for campaign dispatch."""
    threading.Thread(
        target=run_campaign_dispatch_in_background,
        args=(campaign.campaign_id, customer_ids, campaign.channel, campaign.message),
        daemon=True,
    ).start()


def _new_campaign(campaign_name: str, segment: str, channel: str, message: str, status: str) -> Campaign:
    return Campaign(
        campaign_name=campaign_name,
        segment=segment,
        channel=channel,
        message=message,
        status=status,
        sent_count=0,
        delivered_count=0,
        opened_count=0,
        clicked_count=0,
        failed_count=0,
    )


def create_and_launch_campaign(db: Session, campaign_name: str, segment: str, channel: str, message: str) -> Campaign:
    """
    Creates a campaign for a segment and launches it.
    """
    customer_ids = find_audience(db, AudienceFilters(segment=segment))
    campaign = _new_campaign(campaign_name, segment, channel, message, "running")
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    start_dispatch(campaign, customer_ids)
    return campaign


def create_draft_campaign(db: Session, campaign_name: str, channel: str, message: str, filters: AudienceFilters) -> tuple[Campaign, int]:
    """
    Saves a campaign without sending anything. Returns it with the audience size.
    """
    if filters.is_empty():
        raise ValueError("Give a segment or at least one filter")
    customer_ids = find_audience(db, filters)
    campaign = _new_campaign(campaign_name, filters.segment or "custom filters", channel, message, "draft")
    db.add(campaign)
    db.flush()
    db.add(CampaignTarget(campaign_id=campaign.campaign_id, filters=filters.model_dump_json(exclude_none=True)))
    db.commit()
    db.refresh(campaign)
    return campaign, len(customer_ids)


def launch_draft(db: Session, campaign: Campaign) -> bool:
    """
    Launches a draft. Returns False if it is not a draft (any more).
    """
    if campaign.status != "draft":
        return False
    target = db.get(CampaignTarget, campaign.campaign_id)
    filters = (
        AudienceFilters.model_validate_json(target.filters)
        if target
        else AudienceFilters(segment=campaign.segment or "")
    )
    customer_ids = find_audience(db, filters)

    # One database step, so two clicks at the same time cannot launch it twice
    changed = (
        db.query(Campaign)
        .filter(Campaign.campaign_id == campaign.campaign_id, Campaign.status == "draft")
        .update({"status": "running"}, synchronize_session=False)
    )
    db.commit()
    if not changed:
        return False
    db.refresh(campaign)
    start_dispatch(campaign, customer_ids)
    return True


def log_receipt_callback(db: Session, campaign_id: int, customer_id: int, channel: str, status: str) -> dict:
    """
    Processes a delivery status receipt.
    - Updates Customer.communication_status, Customer.last_contacted, Customer.last_campaign_id
    - Increments corresponding Campaign counters
    - Inserts a new record into CampaignEvent (preventing exact duplicates)
    """
    # 1. Verify customer and campaign exist
    customer = db.query(Customer).filter(Customer.customer_id == customer_id).first()
    campaign = db.query(Campaign).filter(Campaign.campaign_id == campaign_id).first()
    
    if not customer:
        return {"error": f"Customer {customer_id} not found"}
    if not campaign:
        return {"error": f"Campaign {campaign_id} not found"}

    # 2. Check for duplicate event state to prevent double-counting
    existing_event = db.query(CampaignEvent).filter(
        CampaignEvent.campaign_id == campaign_id,
        CampaignEvent.customer_id == customer_id,
        CampaignEvent.status == status
    ).first()
    
    if existing_event:
        return {"status": "ignored", "message": "Duplicate event status ignored"}

    # 3. Create CampaignEvent
    event = CampaignEvent(
        campaign_id=campaign_id,
        customer_id=customer_id,
        channel=channel,
        status=status,
        event_time=datetime.now()
    )
    db.add(event)

    # 4. Update Customer record
    customer.communication_status = status
    customer.last_contacted = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    customer.last_campaign_id = campaign_id

    # 5. Update Campaign counter
    if status in ("sent", "delivered", "opened", "clicked", "failed"):
        counter = f"{status}_count"
        setattr(campaign, counter, getattr(Campaign, counter) + 1)

    db.commit()
    return {"status": "success", "event_id": event.event_id, "customer_status": status}
