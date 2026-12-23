from sqlalchemy import Column, Integer, String, Float, Date, DateTime, ForeignKey, Text, Boolean, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

class Customer(Base):
    __tablename__ = "customers"

    customer_id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=True)
    age = Column(Integer, nullable=True)
    gender = Column(String(20), nullable=True)
    phone = Column(String(32), nullable=True)
    email_addr = Column(String(255), nullable=True)
    channel_preference = Column(String(20), nullable=True)
    segment = Column(String(100), nullable=True)
    total_orders = Column(Integer, default=0)
    total_spent = Column(Float, default=0.0)
    avg_order_value = Column(Float, default=0.0)
    favorite_category = Column(String(100), nullable=True)
    last_order_date = Column(String(32), nullable=True)
    days_since_last_order = Column(Integer, default=0)
    churn = Column(Integer, default=0)
    last_contacted = Column(String(32), nullable=True)
    last_campaign_id = Column(Integer, nullable=True)
    communication_status = Column(String(20), nullable=True)

    orders = relationship("Order", back_populates="customer", cascade="all, delete-orphan")
    events = relationship("CampaignEvent", back_populates="customer", cascade="all, delete-orphan")


class Order(Base):
    __tablename__ = "orders"

    order_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.customer_id"), index=True, nullable=False)
    purchase_date = Column(String(32), nullable=True)
    product_category = Column(String(100), nullable=True)
    product_price = Column(Float, nullable=True)
    quantity = Column(Integer, default=1)
    total_amount = Column(Float, default=0.0)
    payment_method = Column(String(50), nullable=True)
    returned = Column(Boolean, default=False)

    customer = relationship("Customer", back_populates="orders")


class Campaign(Base):
    __tablename__ = "campaigns"

    campaign_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    campaign_name = Column(String(255), nullable=False)
    segment = Column(String(100), nullable=True)
    channel = Column(String(20), nullable=True)
    message = Column(Text, nullable=True)
    status = Column(String(20), default="draft")
    created_at = Column(DateTime, server_default=func.now())
    sent_count = Column(Integer, default=0)
    delivered_count = Column(Integer, default=0)
    opened_count = Column(Integer, default=0)
    clicked_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)

    events = relationship("CampaignEvent", back_populates="campaign", cascade="all, delete-orphan")


class CampaignEvent(Base):
    __tablename__ = "campaign_events"

    event_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.campaign_id"), index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.customer_id"), index=True, nullable=False)
    channel = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)  # sent, delivered, opened, clicked, failed
    event_time = Column(DateTime, server_default=func.now())

    campaign = relationship("Campaign", back_populates="events")
    customer = relationship("Customer", back_populates="events")


class CampaignTarget(Base):
    """Who a draft campaign is for. Kept in its own table so that databases
    made by an older version keep working without a migration."""
    __tablename__ = "campaign_targets"

    campaign_id = Column(Integer, ForeignKey("campaigns.campaign_id"), primary_key=True, autoincrement=False)
    filters = Column(Text, nullable=False)  # JSON of AudienceFilters


class AuditLog(Base):
    """One row for every time a hidden email or phone was shown."""
    __tablename__ = "audit_logs"

    audit_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    actor_email = Column(String(255), nullable=False)
    actor_role = Column(String(20), nullable=False)
    action = Column(String(50), nullable=False)
    customer_id = Column(Integer, index=True, nullable=False)
    field = Column(String(20), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class AgentEmail(Base):
    """One row per customer per win-back agent run. Never an address or a name.

    customer_id is the shop's customer number from the churn data, which is not in
    the customers table, so there is no foreign key.
    The row is saved with status "sending" before the email goes out, so a crash
    can never lead to a second email.
    """
    __tablename__ = "agent_emails"
    __table_args__ = (UniqueConstraint("run_id", "customer_id", name="uq_agent_emails_run_customer"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(64), nullable=False, index=True)
    customer_id = Column(Integer, nullable=False, index=True)
    buyer_type = Column(String(20), nullable=False)
    decision = Column(String(20), nullable=False)  # approved or rejected
    # sending, sent, dry_run, refused, failed, skipped, unknown, rejected or cancelled
    status = Column(String(20), nullable=False)
    reason = Column(String(200), nullable=False, default="")
    time = Column(DateTime, nullable=False)  # UTC, when the status last changed
    # Who approved or rejected: an admin ID like "admin-1a2b3c4d", never an email address,
    # or "terminal". Empty for rows from before this column existed.
    decided_by = Column(String(40), nullable=True)


class AgentRun(Base):
    """One row per win-back run, from the API or the terminal. The checkpointer saves the run itself."""
    __tablename__ = "agent_runs"

    run_id = Column(String(64), primary_key=True)
    started_by = Column(String(40), nullable=False)  # an admin ID or "terminal", never an email address
    started_at = Column(DateTime, nullable=False)  # UTC
    # 1 while the run is active, empty when it is finished or cancelled. Unique, so the database
    # itself refuses a second active run.
    active = Column(Integer, nullable=True, unique=True)
    cancelled_by = Column(String(40), nullable=True)  # an admin ID, empty if it was not cancelled
    # JSON: the run's own copy of the template, and the audience. Empty for runs from before templates.
    plan = Column(Text, nullable=True)


class CopilotPlan(Base):
    """A plan the copilot showed. Only an admin can start it, once. The run then gets the same ID."""
    __tablename__ = "copilot_plans"

    plan_id = Column(String(64), primary_key=True)
    created_by = Column(String(40), nullable=False)  # an admin ID, never an email address
    created_at = Column(DateTime, nullable=False)  # UTC
    request = Column(Text, nullable=False)  # JSON: what was asked for, to check it again at the start
    content = Column(Text, nullable=False)  # JSON: the first state of the run, and what else the card shows


class CopilotChat(Base):
    """What the copilot remembers of one chat. Email addresses are taken out. Deleted after a day."""
    __tablename__ = "copilot_chats"

    chat_id = Column(String(64), primary_key=True)
    created_by = Column(String(40), nullable=False)  # an admin ID
    updated_at = Column(DateTime, nullable=False)  # UTC
    messages = Column(Text, nullable=False)  # JSON, the last ones only
    shown = Column(Text, nullable=False)  # JSON: the customer IDs it showed last, this is who "them" means


class OfferTemplate(Base):
    """What a win-back run offers to each group. A run copies it, so an edit never changes a started run."""
    __tablename__ = "offer_templates"

    template_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(60), nullable=False, unique=True)
    occasion = Column(String(60), nullable=False)
    theme_note = Column(String(300), nullable=False, default="")  # for the LLM, never an offer
    offers = Column(Text, nullable=False)  # JSON of agent.offers.GroupOffers
    valid_until = Column(Date, nullable=True)  # the last day, empty if there is none
    archived = Column(Boolean, nullable=False, default=False)
