from fastapi import APIRouter, Depends, File, Query, HTTPException, UploadFile, status
from sqlalchemy.orm import Session
from sqlalchemy import func, String
from database import get_db
from config import max_upload_bytes
from dependencies import require_admin
from models import Order
from schemas import OrderSchema
from services.ingest_service import UploadError, add_orders, read_upload
from typing import List, Optional

router = APIRouter(tags=["Orders"])

@router.get("/orders", response_model=List[OrderSchema])
def get_orders(
    search: Optional[str] = None,
    category: Optional[str] = None,
    returned: Optional[bool] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    query = db.query(Order)
    if search:
        query = query.filter(
            Order.product_category.ilike(f"%{search}%") |
            func.cast(Order.customer_id, String).ilike(f"%{search}%") |
            func.cast(Order.order_id, String).ilike(f"%{search}%")
        )
    if category:
        query = query.filter(Order.product_category == category)
    if returned is not None:
        query = query.filter(Order.returned == returned)
        
    orders = query.order_by(Order.order_id).offset(offset).limit(limit).all()
    return orders

@router.post("/ingest/orders", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def upload_orders(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Add orders from a .csv or .xlsx file. Upload the customers first."""
    try:
        # One byte more than allowed is enough to know that the file is too large
        content = file.file.read(max_upload_bytes() + 1)
        return add_orders(db, read_upload(file.filename, content))
    except UploadError as e:
        raise HTTPException(e.status_code, str(e))
