import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent.tables import prepare_tables
from config import allowed_origins, docs_enabled
from database import engine
from dependencies import get_current_user
from models import Base
from routers import analytics, auth, campaigns, chat, customers, offer_templates, orders, receipt, winback
from services.privacy import HideQueryString

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
logging.getLogger("uvicorn.access").addFilter(HideQueryString())

# Create database tables
Base.metadata.create_all(bind=engine)
# create_all does not add new columns to a table that already exists
prepare_tables()

app = FastAPI(
    title="UPCRM Backend MVP", 
    description="Backend API for customer segmentation, campaign automation, and AI copilot marketing.",
    version="1.0",
    # The docs pages have no login, so they are off unless .env turns them on
    openapi_url="/openapi.json" if docs_enabled() else None,
)

# Only the frontend addresses from .env. The login token is sent in a header,
# not in a cookie, so credentials stay off.
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

# Public: only login and health
app.include_router(auth.router)

# Everything else needs a login. New routers belong in this list.
for module in (chat, customers, orders, campaigns, receipt, analytics, winback, offer_templates):
    app.include_router(module.router, dependencies=[Depends(get_current_user)])

@app.get("/")
def health():
    return {"status": "ok", "service": "UPCRM Backend"}
