from fastapi import APIRouter, Depends, File, Query, HTTPException, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
from config import max_upload_bytes
from dependencies import get_current_user, require_admin
from models import AuditLog, Customer
from schemas import CustomerSchema, RevealRequest, RevealResponse
from services.auth_service import User
from services.ingest_service import UploadError, add_customers, read_upload
from services.segmentation_service import UnknownSegmentError, segment_filter
from typing import List, Optional

router = APIRouter(tags=["Customers"])

@router.get("/customers", response_model=List[CustomerSchema])
def get_customers(
    segment: Optional[str] = None,
    channel: Optional[str] = None,
    days_inactive_min: Optional[int] = Query(None, description="More than this many days since the last order"),
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(Customer)
    if segment is not None:
        try:
            query = query.filter(segment_filter(db, segment))
        except UnknownSegmentError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    if channel:
        query = query.filter(func.lower(Customer.channel_preference) == channel.lower())
    if days_inactive_min is not None:
        query = query.filter(Customer.days_since_last_order > days_inactive_min)
    if search:
        matches = Customer.name.ilike(f"%{search}%")
        # A search by email or phone would tell a viewer what the mask hides
        if user.role == "admin":
            matches = matches | Customer.email_addr.ilike(f"%{search}%") | Customer.phone.ilike(f"%{search}%")
        query = query.filter(matches)
    
    customers = query.order_by(Customer.customer_id).offset(offset).limit(limit).all()
    return customers

@router.get("/customers/{customer_id}", response_model=CustomerSchema)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.customer_id == customer_id).first()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer with ID {customer_id} not found"
        )
    return customer

@router.post("/customers/{customer_id}/reveal", response_model=RevealResponse)
def reveal_contact(
    customer_id: int,
    body: RevealRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin)
):
    """Show one hidden email or phone. Every call is written to audit_logs first."""
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Customer with ID {customer_id} not found")
    value = customer.email_addr if body.field == "email" else customer.phone
    db.add(AuditLog(
        actor_email=admin.email,
        actor_role=admin.role,
        action="reveal_contact",
        customer_id=customer_id,
        field=body.field
    ))
    db.commit()  # If this fails, nothing is revealed
    return RevealResponse(customer_id=customer_id, field=body.field, value=value)

@router.post("/ingest/customers", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def upload_customers(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Add customers from a .csv or .xlsx file."""
    try:
        # One byte more than allowed is enough to know that the file is too large
        content = file.file.read(max_upload_bytes() + 1)
        return add_customers(db, read_upload(file.filename, content))
    except UploadError as e:
        raise HTTPException(e.status_code, str(e))
