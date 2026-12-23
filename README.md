# UPCRM

**Find the customers who are about to leave, and win them back.**

UPCRM is a CRM for customer retention. A churn model ranks the customers who are at risk, an AI agent writes a personal email for each one, and a person approves every email before it is sent.

It is a learning project. It shows how a real re-engagement system can work, from raw sales data to a delivered email.

![Dashboard](docs/screenshots/dashboard.png)

## How it works

```mermaid
flowchart LR
    A[Sales data] --> B[Churn model]
    B --> C[Risk groups]
    C --> D[pick]
    subgraph Agent [LangGraph agent]
        D --> E[draft]
        E --> F[check]
        F -- failed once --> E
        F --> G{{approve: a person decides}}
        G -- write again --> H[rewrite]
        H --> G
        G --> I[send]
        I --> J[log]
    end
```

1. **Rank.** XGBoost scores every customer. The ranking is `churn score x log(1 + net spend)`, so valuable customers come first.
2. **Group.** Code puts each customer in a group, and the group decides the offer.
3. **Draft.** An LLM writes 2 or 3 warm sentences. Code adds the greeting, the offer, the last valid day and the opt-out line.
4. **Check.** Plain Python rejects wrong offers, invented facts, false time claims, deadlines and links.
5. **Approve.** The run pauses. An admin approves, edits, rejects or rewrites each email.
6. **Send and log.** Approved emails go out one by one, and every result is saved.

| Group | Rule | Customers | Win back | Christmas special |
|---|---|---|---|---|
| Critical | High risk and quiet for over 180 days | 1,092 | 30% | 50% |
| High | Other high risk, or anyone quiet for over 180 days | 761 | 20% | 25% |
| Other | Everyone else | 2,445 | 10% | 15% |

Admins can create their own templates with a percentage off, free delivery or money off. No offer can be above 50%.

## The AI copilot

```text
How many customers are at risk?
Show the top 5
Mail them a Christmas sale, 25 plus 25 percent
```

The copilot looks up the customers and prepares a plan. The LLM only chooses a tool. Every number, offer and plan is written by code. The copilot cannot start a run, approve an email or send one.

![Copilot refusing unsafe requests](docs/screenshots/copilot.png)

## Safety

- **A person approves every email.** There is no way around it, in the app or in the chat.
- **The LLM that writes the emails never sees the offer.** It also never gets a name, an address or how much the customer spent.
- **No double emails.** Nobody gets a second email within 30 days. If the program stops while sending, that email is marked `unknown` and is not sent again.
- **Test mode by default.** With `DRY_RUN=true` nothing is sent. With real sending on, `send_email()` still refuses every address that is not in `TEST_EMAILS`.
- **Runs survive a restart.** LangGraph saves every step in SQLite, without names or addresses.
- **Contacts are masked.** An admin can show one email or phone number at a time, and each time is written to an audit log.

![Email approval](docs/screenshots/email-approval.png)

## The churn model

- **Data:** [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) from UCI, about 1 million rows from a UK online shop, 2009 to 2011.
- **Churn:** the customer bought something in the year before a cutoff date, and nothing in the 90 days after it.
- **Split by time:** trained on a June 2011 snapshot (4,330 customers) and tested on a September 2011 snapshot (4,317 customers).

| Model | Validation ROC-AUC | Test ROC-AUC | Test PR-AUC | Test F1 |
|---|---|---|---|---|
| Rule: quiet for more than 90 days | 0.709 | 0.662 | 0.598 | 0.678 |
| Logistic regression | 0.819 | 0.764 | 0.735 | 0.725 |
| **XGBoost (used)** | **0.829** | 0.765 | 0.725 | 0.726 |
| 1D-CNN on 52 weeks of activity | 0.820 | 0.768 | 0.713 | 0.733 |

**What we learned**

- The three learned models clearly beat the simple rule, but they are **tied with each other**. The 95% range for the CNN against XGBoost is -0.004 to +0.011. XGBoost was chosen on the validation score, before the final test.
- The probabilities are too high: the model predicts about 63% churn on average, and the real test rate was 49%. So UPCRM uses the scores to **rank** customers and never shows them as percentages.
- Refunds mattered. A customer in the first top 10 had ordered for 77,556 and cancelled all of it. The ranking now uses spend after refunds.

The full comparison is in [`backend/ml/churn_training.ipynb`](backend/ml/churn_training.ipynb).

## What is real and what is simulated

| Part | Status |
|---|---|
| Churn model, risk groups, email drafts, approval | Real |
| Emails from the **Email approval** page | Real, but only to the test addresses |
| Results on the **Campaigns** page (delivered, opened, clicked) | **Simulated** with random numbers |
| SMS and WhatsApp | **Simulated** |
| "Your offer is already on your account" and unsubscribe | Demo text, there is no shop system behind it |

The Dashboard, Customers and Campaigns pages use a separate demo dataset. At risk and Email approval use the Online Retail data, so the numbers do not match.

## Tech stack

- **Machine learning:** XGBoost, scikit-learn, PyTorch, pandas
- **Agent:** LangGraph with a SQLite checkpointer, Gemini with Groq as a backup
- **Backend:** FastAPI, SQLAlchemy, SQLite (or MySQL), JWT login with admin and viewer roles
- **Frontend:** React, TypeScript, Vite, TanStack Router, Tailwind CSS, Recharts

## Run it

You need Python 3.12 and Node.js. The commands are for Windows PowerShell.

**1. Install**

```powershell
git clone https://github.com/SoubhLance/UPCRM.git
cd UPCRM
conda create -p venv python=3.12
conda activate .\venv
pip install -r backend\requirements-dev.txt
```

**2. Settings**

```powershell
cd backend
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
python hash_password.py
```

The first Python command makes a value for `JWT_SECRET`. The second makes a password hash. Run it once for the admin and once for the viewer. Put the values in `.env`, with a Gemini or Groq key for the AI. Leave `DRY_RUN=true`.

**3. Data**

Download [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) and save it as `backend\data\raw\online_retail_II.xlsx`. Then, still in `backend`:

```powershell
python ml\prepare_retail.py
python seed.py
```

The trained model is already in the repo. To train it again, install PyTorch, matplotlib and ipykernel too, and run the notebook.

**4. Start**

```powershell
cd ..
.\dev.cmd
```

This starts the backend and the frontend, and opens http://localhost:5173.

**Tests:** run `pytest` in `backend`. They use a temporary database and a fake LLM, and send no emails.

**Terminal version of the agent:** `python backend\agent\run_agent.py`

## Project structure

```text
backend/
  agent/      LangGraph agent, checks, offers, templates, copilot
  ml/         data preparation, training notebook, ranking, saved models
  routers/    API routes
  services/   login, email, campaigns, analytics
  tests/      pytest tests
frontend/frontend/src/
  routes/     one file for each page
  components/ shared parts
dev.cmd       starts everything
```

## Limits

- **Nobody has measured whether the emails bring customers back.** That needs a real shop and a group of customers who get no email.
- The model was trained and tested on one shop. The test covers one period, the months before Christmas, and most test customers were also in the training snapshot.
- `avg_basket` and the 30, 90 and 180 day spend still count orders that were refunded later.
- Login has no limit on wrong passwords yet, so do not put it online as it is.

## Author

**Soubhik Sadhu**, B.Tech CSE (AI and ML), SRM Institute of Science and Technology. GitHub: [SoubhLance](https://github.com/SoubhLance)

Data: Chen, D. (2019). Online Retail II. UCI Machine Learning Repository. CC BY 4.0.
