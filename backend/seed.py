"""Load the built-in demo data. Run from any folder: python backend/seed.py"""
from database import SessionLocal, engine
from models import Base
from services.ingest_service import seed_customers, seed_orders

def show(title: str, result: dict):
    print(f"{title}: added {result['added']}, skipped {result['skipped']}, total {result['total_in_db']}")
    for reason, count in result["skip_reasons"].items():
        print(f"  skipped {count}: {reason}")

def seed():
    # Ensure tables are created
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        show("Customers", seed_customers(db))
        show("Orders", seed_orders(db))
    print("Seeding complete!")

if __name__ == "__main__":
    seed()
