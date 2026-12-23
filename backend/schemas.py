from pydantic import BaseModel, ConfigDict, Field, field_serializer
from typing import Literal, Optional
from datetime import datetime
from services.privacy import mask_email, mask_phone

EventStatus = Literal["sent", "delivered", "opened", "clicked", "failed"]


class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=200)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
    email: str
    role: Literal["admin", "viewer"]


class RevealRequest(BaseModel):
    field: Literal["email", "phone"]


class RevealResponse(BaseModel):
    customer_id: int
    field: Literal["email", "phone"]
    value: Optional[str] = None


class CustomerSchema(BaseModel):
    customer_id: int
    name: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    email_addr: Optional[str] = None
    channel_preference: Optional[str] = None
    segment: Optional[str] = None
    total_orders: int
    total_spent: float
    avg_order_value: float
    favorite_category: Optional[str] = None
    last_order_date: Optional[str] = None
    days_since_last_order: int
    churn: int
    last_contacted: Optional[str] = None
    last_campaign_id: Optional[int] = None
    communication_status: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    # Every response built from this schema is masked. The full value is only
    # available from POST /customers/{id}/reveal.
    @field_serializer("email_addr")
    def _mask_email(self, value: Optional[str]) -> Optional[str]:
        return mask_email(value)

    @field_serializer("phone")
    def _mask_phone(self, value: Optional[str]) -> Optional[str]:
        return mask_phone(value)


class OrderSchema(BaseModel):
    order_id: int
    customer_id: int
    purchase_date: Optional[str] = None
    product_category: Optional[str] = None
    product_price: Optional[float] = None
    quantity: int
    total_amount: float
    payment_method: Optional[str] = None
    returned: bool

    model_config = ConfigDict(from_attributes=True)


class CampaignCreateSchema(BaseModel):
    campaign_name: str = Field(min_length=1, max_length=255)
    segment: str = Field(min_length=1, max_length=100)
    channel: str = Field(min_length=1, max_length=20)
    message: str = Field(min_length=1, max_length=5000)


class CampaignSchema(BaseModel):
    campaign_id: int
    campaign_name: str
    segment: Optional[str] = None
    channel: Optional[str] = None
    message: Optional[str] = None
    status: str
    created_at: datetime
    sent_count: int
    delivered_count: int
    opened_count: int
    clicked_count: int
    failed_count: int

    model_config = ConfigDict(from_attributes=True)


class CampaignEventSchema(BaseModel):
    event_id: int
    campaign_id: int
    customer_id: int
    channel: str
    status: str
    event_time: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    chat_id: Optional[str] = Field(default=None, max_length=64)  # empty for a new chat


class ReceiptSchema(BaseModel):
    campaign_id: int
    customer_id: int
    channel: str = Field(max_length=20)
    status: EventStatus
