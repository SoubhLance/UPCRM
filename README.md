# UPCRM 🚀

### AI-Powered Customer Re-engagement Platform

UPCRM is an AI-native CRM platform that helps businesses identify inactive customers, create personalized campaigns, automate customer communication, and monitor campaign performance through real-time analytics.

Built as an end-to-end full-stack system using **React + TypeScript + FastAPI + MySQL**, UPCRM combines AI agents with CRM workflows to deliver personalized re-engagement at scale.

---

# ▶️ Run the backend

```text
cd backend
pip install -r requirements-dev.txt
copy .env.example .env          (then fill in the values, see the comments)
python hash_password.py         (makes a password hash for .env)
python seed.py                  (loads the built-in demo data)
uvicorn main:app --reload
pytest                          (uses a temporary database)
```

Two roles: **admin** (everything) and **viewer** (read only). Emails and phones are masked. An admin can show one at a time, and each time is written to `audit_logs`.

---

# ✨ Features

* 🤖 AI Copilot (finds customers at risk and prepares win-back emails)
* 👥 Customer Segmentation Engine
* 📩 Personalized Message Generation
* 📧 Email Channel Integration (SMTP)
* 📱 SMS & WhatsApp Architecture Support
* 🔄 Asynchronous Callback Pipeline
* 📊 Analytics Dashboard
* 🗄 Database Viewer
* 🔍 Search & Filtering
* 📈 Campaign Performance Tracking
* 📝 Campaign Event Logging
* 🔌 Provider-Agnostic Architecture

---

# 🏗 Architecture

```text
Data Ingestion
      ↓
AI Copilot
      ↓
Segmentation Engine
      ↓
Personalization
      ↓
Campaign Creation
      ↓
Channel Service
      ↓
Receipt Callback
      ↓
Database Update
      ↓
Analytics Dashboard
```

---

# ⚙️ Tech Stack

## Frontend

* React
* TypeScript
* Vite
* Tailwind CSS
* Recharts
* Framer Motion

## Backend

* FastAPI
* SQLAlchemy
* Pydantic
* AsyncIO

## Database

* SQLite (default, local file)
* MySQL (set `DATABASE_URL`)

## AI Stack

* Gemini 2.5 Flash
* Groq (Fallback)
* Tool Calling Agent

## Data Processing

* Pandas

## Communication Layer

* Gmail SMTP
* Twilio SMS (Production Ready)
* Twilio WhatsApp API (Production Ready)

---

# 📂 Database Schema

## Customers

Stores:

* Customer information
* Total spending
* Favorite category
* Channel preference
* Churn status
* Communication status

---

## Orders

Stores:

* Purchase history
* Product category
* Amount
* Quantity
* Payment information

---

## Campaigns

Stores:

* Campaign metadata
* Segment
* Message
* Channel
* Delivery metrics

---

## Campaign Events

Acts as an audit log.

Stores:

* Sent
* Delivered
* Opened
* Clicked
* Failed

events for every communication.

---

# 🤖 AI Copilot

An admin can ask who is at risk and let it prepare win-back emails.

Example:

```text
How many customers are at risk?
Show the top 5
Mail them a Christmas sale, 25 plus 25 percent
```

The copilot:

1. Chooses a tool. Code looks up the numbers and writes the answer, never the AI.
2. Shows a plan with the customers, the offer, the last valid day and test mode or real sending.
3. Starts nothing. An admin clicks Start within 30 minutes, and everything is checked again.
4. Never approves or sends. An admin reads and approves every email on the Email approval page.

---

# 🎯 Customer Segmentation

UPCRM identifies:

### Inactive Customers

```python
days_since_last_order > 90
```

### High Value Customers

```python
total_spent > 10000
```

### At-Risk Customers

Based on:

* Order frequency
* Purchase patterns
* Existing churn labels

---

# 💬 Personalization Engine

Messages are dynamically generated using:

* Customer name
* Favorite category
* Spending behavior
* Preferred channel

Example:

```text
Hi John,

We've missed you!

Enjoy 10% OFF on your next purchase from Electronics.

Use code WELCOME10.

Regards,
UPCRM Team
```

---

# 📬 Multi-Channel Communication

Supported channels:

### Email

* Gmail SMTP
* Real implementation

### SMS

* Simulated workflow
* Twilio-ready architecture

### WhatsApp

* Simulated workflow
* Twilio WhatsApp API ready

---

# 🔄 Event Lifecycle

Each campaign follows:

```text
Sent
 ↓
Delivered
 ↓
Opened
 ↓
Clicked
```

or

```text
Failed
```

Callbacks update:

* Customer status
* Last contacted time
* Campaign metrics
* Event logs

---

# 📊 Analytics Dashboard

Visualizations include:

* Revenue Trends
* Campaign Funnel
* Open Rate
* Click Rate
* Delivery Metrics
* Segment Distribution
* Category Analytics

Built using Recharts.

---

# 🗄 Database Viewer

Supports:

### Customers

Search and filter customer records.

### Orders

View purchase history.

### Campaigns

Track campaign metrics.

### Campaign Events

Inspect message lifecycle events.

---

# 📧 SMTP Email Delivery

Campaign messages are simulated and their results are random. Real emails come from Email approval, and from an optional campaign summary to the address in `CAMPAIGN_SUMMARY_EMAIL`.

`send_email()` refuses every address that is not in `TEST_EMAILS`, and sends nothing while `DRY_RUN=true` (the default).

Dataset email addresses are never contacted.

---

# 💌 Win-back Agent API (admin only)

* `GET /agent/at-risk`: customers with a high, medium or low risk, compared with the others
* `POST /agent/runs`: start a run for a template and an audience, or for up to 5 chosen customers with a template for each
* `POST /chat`: ask the copilot. It answers, and can add a plan. Send the `chat_id` back, so it remembers the chat
* `POST /agent/plans/{plan_id}/start`: start a plan of the copilot, once and within 30 minutes. If something changed, a new plan comes back and nothing starts
* `GET /agent/runs` and `GET /agent/runs/{run_id}`: all runs, or one run with its drafts
* `POST /agent/runs/{run_id}/answer`: approve, reject or edit the current draft, or let it be written again (by the AI at most 3 times, as the standard text, or for another template)
* `POST /agent/runs/{run_id}/check`: check a text while it is typed, nothing is saved
* `POST /agent/runs/{run_id}/continue`: go on with a run that stopped, for example after a restart
* `POST /agent/runs/{run_id}/cancel`: end a waiting or stopped run for good

Only one run can be active in total, in the API and in the terminal (`agent/run_agent.py`). Every response to an admin says if `DRY_RUN` is on.

---

# 🔐 Design Philosophy

UPCRM follows:

* Modular architecture
* Provider agnostic communication layer
* Explainable segmentation
* AI-assisted workflows
* Scalable event-driven design

---

# 🚀 Future Enhancements

* XGBoost churn prediction model
* Redis queue
* Celery workers
* Twilio SMS integration
* WhatsApp Business API integration
* Kafka event streaming
* PostgreSQL migration
* Role-based access control
* Multi-tenant support

---

# 📸 Workflow

```text
CSV Upload
     ↓
AI Copilot
     ↓
Segmentation
     ↓
Personalization
     ↓
Campaign Creation
     ↓
Email / SMS / WhatsApp
     ↓
Receipt Callback
     ↓
Campaign Events
     ↓
Analytics Dashboard
```

---

# 👨‍💻 Author

**Soubhik Sadhu**

B.Tech CSE (AI & ML)

SRM Institute of Science and Technology

GitHub: **SoubhLance**

---

### UPCRM — AI-powered customer re-engagement made simple.
