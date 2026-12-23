from sqlalchemy.orm import Session
from sqlalchemy import func
from models import Campaign, CampaignEvent

def get_campaigns_analytics(db: Session, campaigns_query) -> list[dict]:
    """
    Computes rates for all campaigns of a query, from CampaignEvent (source of truth).
    Always 2 database queries, no matter how many campaigns there are.
    """
    ids = campaigns_query.order_by(None).with_entities(Campaign.campaign_id)
    counts = {}
    rows = (
        db.query(CampaignEvent.campaign_id, CampaignEvent.status, func.count())
        .filter(CampaignEvent.campaign_id.in_(ids))
        .group_by(CampaignEvent.campaign_id, CampaignEvent.status)
    )
    for campaign_id, status, count in rows:
        counts.setdefault(campaign_id, {})[status] = count
    return [_with_rates(c, counts.get(c.campaign_id, {})) for c in campaigns_query]


def get_campaign_analytics(db: Session, campaign_id: int) -> dict:
    results = get_campaigns_analytics(db, db.query(Campaign).filter(Campaign.campaign_id == campaign_id))
    return results[0] if results else {"error": "Campaign not found"}


def _with_rates(campaign: Campaign, counts: dict) -> dict:
    sent_cnt = counts.get("sent", 0)
    delivered_cnt = counts.get("delivered", 0)
    opened_cnt = counts.get("opened", 0)
    clicked_cnt = counts.get("clicked", 0)
    failed_cnt = counts.get("failed", 0)

    # Calculate rates (guard against division by zero)
    delivery_rate = round((delivered_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    open_rate = round((opened_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    ctr = round((clicked_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    failure_rate = round((failed_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0

    return {
        "campaign_id": campaign.campaign_id,
        "campaign_name": campaign.campaign_name,
        "status": campaign.status,
        "segment": campaign.segment,
        "channel": campaign.channel,
        "message": campaign.message,
        "created_at": campaign.created_at,
        "sent_count": sent_cnt,
        "delivered_count": delivered_cnt,
        "opened_count": opened_cnt,
        "clicked_count": clicked_cnt,
        "failed_count": failed_cnt,
        "counts": {
            "sent": sent_cnt,
            "delivered": delivered_cnt,
            "opened": opened_cnt,
            "clicked": clicked_cnt,
            "failed": failed_cnt
        },
        "rates": {
            "delivery_rate": delivery_rate,
            "open_rate": open_rate,
            "ctr": ctr,
            "failure_rate": failure_rate
        },
        "funnel": {
            "sent": sent_cnt,
            "delivered": delivered_cnt,
            "opened": opened_cnt,
            "clicked": clicked_cnt
        }
    }

def get_system_analytics(db: Session) -> dict:
    """
    Computes system-wide aggregate stats over all campaigns.
    """
    sent_cnt = db.query(CampaignEvent).filter(CampaignEvent.status == "sent").count()
    delivered_cnt = db.query(CampaignEvent).filter(CampaignEvent.status == "delivered").count()
    opened_cnt = db.query(CampaignEvent).filter(CampaignEvent.status == "opened").count()
    clicked_cnt = db.query(CampaignEvent).filter(CampaignEvent.status == "clicked").count()
    failed_cnt = db.query(CampaignEvent).filter(CampaignEvent.status == "failed").count()

    delivery_rate = round((delivered_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    open_rate = round((opened_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    ctr = round((clicked_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0
    failure_rate = round((failed_cnt / sent_cnt * 100), 2) if sent_cnt > 0 else 0.0

    return {
        "total_campaigns": db.query(Campaign).count(),
        "aggregate_counts": {
            "sent": sent_cnt,
            "delivered": delivered_cnt,
            "opened": opened_cnt,
            "clicked": clicked_cnt,
            "failed": failed_cnt
        },
        "aggregate_rates": {
            "delivery_rate": delivery_rate,
            "open_rate": open_rate,
            "ctr": ctr,
            "failure_rate": failure_rate
        }
    }
