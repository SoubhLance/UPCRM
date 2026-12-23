"""The offers: groups, templates, the offer lines and the tone. With the made-up shop from test_agent.py."""
import json
import re
import sys
from datetime import date

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import database
from agent import drafting, nodes, offers, run_agent, runs, sending
from agent.checks import check_draft
from agent.drafting import build_body
from agent.graph import EMPTY_STATE, build_graph, run_config, sqlite_checkpointer
from agent.groups import group_of
from agent.offers import MAX_PERCENT_OFF, OLD_OFFER, offer_line, offer_text
from models import AgentRun, OfferTemplate
from test_agent import FIRST, GOOD, FakeModel, llm, mail, shop  # noqa: F401
from test_winback_api import answer, begin, reject_all, start, wait

WIN_BACK, CHRISTMAS = 1, 2
MISS = {"subject": "We miss you", "message": "It has been a while and we have missed you. Thank you for shopping with us."}


def percent(value):
    return {"type": "percent", "percent": value}


def money(amount, above):
    return {"type": "money_off", "amount": amount, "above": above}


def delivery(above):
    return {"type": "free_delivery", "above": above}


def fields(**changes):
    return {"name": "Spring", "occasion": "Spring", "theme_note": "Light and fresh.", "valid_until": None,
            "offers": {"critical": percent(40), "high": money(10, 50), "other": delivery(25)}, **changes}


def with_offer(offer, **changes):
    return fields(offers={"critical": offer, "high": percent(1), "other": percent(1)}, **changes)


def on_day(monkeypatch, day):
    monkeypatch.setattr(offers, "today", lambda: date.fromisoformat(day))


@pytest.fixture(autouse=True)
def before_christmas(monkeypatch):
    on_day(monkeypatch, "2026-12-01")
    monkeypatch.setattr("agent.templates.today", lambda: offers.today())


@pytest.fixture
def big_shop(tmp_path, monkeypatch):
    """Nine customers. 209, 208 and 207 have a high risk. 209 and 206 are quiet for a long time."""
    days = {209: 300, 208: 180, 207: 90, 206: 300, 205: 91, 204: 90, 203: 30, 202: 20, 201: 5}
    lines = ["customer_id,recency_days,frequency,net_spend,score,churn"]
    lines += [f"{number},{quiet},6,50,{(number - 200) / 10},1" for number, quiet in days.items()]
    path = tmp_path / "retail_test.csv"
    path.write_text("\n".join(lines))
    monkeypatch.setattr(nodes, "RETAIL_TEST", path)
    monkeypatch.setattr(nodes, "load_model", lambda: (FakeModel(), ["recency_days", "frequency", "net_spend", "score"]))


# --- Groups ---

@pytest.mark.parametrize("risk, days, group", [
    ("high", 181, "critical"), ("high", 180, "high"), ("high", 64, "high"), ("high", 0, "high"),
    ("medium", 291, "high"), ("low", 181, "high"), ("medium", 180, "other"), ("medium", 100, "other"), ("low", 5, "other"),
])
def test_groups(risk, days, group):
    assert group_of(risk, days) == group


def test_each_group_gets_its_own_offer(big_shop, llm, admin):
    run = start_with(admin, CHRISTMAS)
    assert [(d["customer_id"], d["group"], d["offer"]) for d in run["drafts"]] == [
        (209, "critical", "50% off"), (208, "high", "25% off"), (207, "high", "25% off"),
        (206, "high", "25% off"), (205, "other", "15% off")]
    for d in run["drafts"]:
        assert d["body"].count(f"Your {d['offer']} is already on your account") == 1
        assert d["body"].count("Valid until 25 December 2026.") == 1 and d["problems"] == []


def start_with(admin, template_id, audience="all"):
    response = begin(admin, template_id, audience)
    assert response.status_code == 202, response.text
    return wait(admin, response.json()["run_id"])


@pytest.mark.parametrize("audience, expected", [
    ("critical", [209]), ("high", [208, 207, 206]), ("other", [205, 204, 203, 202, 201]),
    ("all", [209, 208, 207, 206, 205]),
])
def test_audience(big_shop, llm, admin, audience, expected):
    run = start_with(admin, WIN_BACK, audience)
    assert [d["customer_id"] for d in run["drafts"]] == expected and run["audience"] == audience


def test_a_recent_email_does_not_move_others_to_another_group(big_shop, llm, admin):
    for number in (209, 208):
        sending._save("old", {"customer_id": number, "buyer_type": "regular"}, "approved", "sent", "")
    run = start_with(admin, WIN_BACK)
    assert [(d["customer_id"], d["group"]) for d in run["drafts"]] == [
        (207, "high"), (206, "high"), (205, "other"), (204, "other"), (203, "other")]


def test_the_at_risk_page_and_a_run_agree(big_shop, llm, admin):
    listed = {c["customer_id"]: c["group"] for c in admin.get("/agent/at-risk").json()["customers"]}
    assert listed[206] == "high"  # a medium risk, but quiet for 300 days
    run = start_with(admin, WIN_BACK)
    assert {d["customer_id"]: d["group"] for d in run["drafts"]}.items() <= listed.items()


def test_a_started_run_keeps_its_groups(big_shop, llm, admin, monkeypatch):
    run = start_with(admin, WIN_BACK)
    before = [(d["group"], d["offer"], d["body"]) for d in run["drafts"]]
    monkeypatch.setattr(nodes, "group_of", lambda risk, days: "other")  # the rule changes during the run
    assert {c["group"] for c in admin.get("/agent/at-risk").json()["customers"]} == {"other"}
    path = f"/agent/runs/{run['run_id']}"
    assert [(d["group"], d["offer"], d["body"]) for d in admin.get(path).json()["drafts"]] == before
    for d in run["drafts"]:
        answered = admin.post(f"{path}/answer", json={"customer_id": d["customer_id"], "action": "approve"})
        assert answered.status_code in (200, 202), answered.text
        wait(admin, run["run_id"])
    done = admin.get(path).json()
    assert done["status"] == "finished" and [(d["group"], d["offer"], d["body"]) for d in done["drafts"]] == before


# --- Templates ---

def test_the_first_templates(admin):
    page = admin.get("/agent/templates").json()
    assert page["max_percent_off"] == MAX_PERCENT_OFF == 50 and page["dry_run"] is True
    assert [(t["name"], t["offer_texts"], t["valid_until"], t["expired"]) for t in page["templates"]] == [
        ("Win back", {"critical": "30% off", "high": "20% off", "other": "10% off"}, None, False),
        ("Christmas special", {"critical": "50% off", "high": "25% off", "other": "15% off"}, "2026-12-25", False)]
    for t in page["templates"]:  # they pass their own rules, so they can be edited
        body = {k: t[k] for k in ("name", "occasion", "theme_note", "offers", "valid_until")}
        assert admin.post(f"/agent/templates/{t['template_id']}", json=body).status_code == 200


def test_only_an_admin_can_use_templates(viewer, client):
    for method, path in (("GET", ""), ("POST", ""), ("POST", "/1"), ("POST", "/1/copy"), ("POST", "/1/archive")):
        assert viewer.request(method, f"/agent/templates{path}").status_code == 403
        assert client.request(method, f"/agent/templates{path}").status_code == 401


def test_create_edit_copy_archive(shop, llm, admin):
    new = admin.post("/agent/templates", json=fields())
    assert new.status_code == 201 and new.json()["offer_texts"] == {
        "critical": "40% off", "high": "$10 off above $50", "other": "free delivery above $25"}
    path = f"/agent/templates/{new.json()['template_id']}"
    assert admin.post("/agent/templates", json=fields(name=" sPRING ")).status_code == 409
    assert admin.post(path, json=fields(name="Summer", valid_until="2026-12-01")).json()["name"] == "Summer"
    assert admin.post(path, json=fields(name="win back")).status_code == 409
    copies = [admin.post(f"{path}/copy").json() for _ in range(2)]
    assert [c["name"] for c in copies] == ["Summer (copy)", "Summer (copy 2)"]
    assert copies[0]["offers"] == new.json()["offers"] and copies[0]["valid_until"] == "2026-12-01"

    assert admin.post(f"{path}/archive").json()["archived"] is True
    assert admin.post(path, json=fields()).status_code == 409
    refused = begin(admin, new.json()["template_id"])
    assert refused.status_code == 409 and "archived" in refused.json()["detail"]
    assert admin.post(f"{path}/copy").json()["archived"] is False
    assert begin(admin, 999).status_code == 404 and admin.post("/agent/templates/999/copy").status_code == 404
    assert admin.get("/agent/runs").json()["runs"] == []


def test_archived_first_templates_do_not_come_back(admin):
    for number in (1, 2):
        admin.post(f"/agent/templates/{number}/archive")
    assert [t["archived"] for t in admin.get("/agent/templates").json()["templates"]] == [True, True]


@pytest.mark.parametrize("offer, words", [
    (percent(51), "51% is too much, the maximum is 50% off"), (percent(90), "maximum"), (percent(0), "at least 1%"),
    (percent(-5), "at least"), (percent(20.5), ""), (percent("30"), ""), (percent(True), ""),
    ({"type": "percent"}, ""), ({**percent(20), "above": 5}, ""), ({"type": "free_mug", "above": 5}, ""), (None, ""),
    (delivery(0), "must be from"), (delivery(10_001), "must be from"), ({"type": "free_delivery"}, ""),
    (money(26, 50), "more than 50% off"), (money(50, 0), "must be from"), (money(0, 50), "must be from"),
    (money(5, None), ""),
])
def test_offers_that_are_refused(admin, offer, words):
    for path in ("/agent/templates", "/agent/templates/1"):
        response = admin.post(path, json=with_offer(offer))
        assert response.status_code == 422 and words in response.text, response.text
    assert [t["name"] for t in admin.get("/agent/templates").json()["templates"]] == ["Win back", "Christmas special"]


@pytest.mark.parametrize("offer, text", [
    (percent(50), "50% off"), (percent(1), "1% off"), (money(25, 50), "$25 off above $50"),
    (delivery(1200), "free delivery above $1,200"),
])
def test_offers_that_are_fine(admin, offer, text):
    response = admin.post("/agent/templates", json=with_offer(offer))
    assert response.status_code == 201 and response.json()["offer_texts"]["critical"] == text


@pytest.mark.parametrize("changes, words", [
    ({"name": " "}, "name is missing"), ({"occasion": ""}, "occasion is missing"), ({"name": "x" * 61}, "at most 60"),
    ({"theme_note": "x " * 200}, "at most 300"), ({"theme_note": "Tell them about 50% off"}, "50%"),
    ({"theme_note": "Say the sale ends on Friday"}, "sale"), ({"theme_note": "Order by 25 December"}, "25 December"),
    ({"theme_note": "Write to help@shop.test"}, "help@shop.test"), ({"occasion": "Big discount day"}, "discount"),
    ({"name": "me@shop.test"}, "email address"), ({"valid_until": "2026-11-30"}, "in the past"),
    ({"valid_until": "soon"}, ""), ({"extra": 1}, ""),
])
def test_other_fields_are_checked(admin, changes, words):
    response = admin.post("/agent/templates", json=fields(**changes))
    assert response.status_code == 422 and words in response.text, response.text


def test_changed_database_cannot_get_around_the_maximum(admin, db):
    row = admin.get("/agent/templates").json() and db.get(OfferTemplate, WIN_BACK)
    row.offers = row.offers.replace("30", "90")
    db.commit()
    response = begin(admin, WIN_BACK)
    assert response.status_code == 409 and "not allowed" in response.json()["detail"]


# --- A run keeps its own copy ---

def test_later_edits_do_not_change_a_started_run(shop, llm, mail, admin):
    run = start_with(admin, WIN_BACK)
    admin.post("/agent/templates/1", json=fields(name="Changed", valid_until="2026-12-02"))
    admin.post("/agent/templates/1/archive")
    after = answer(admin, run, 106, "edit", subject="A kind hello to you").json()
    assert after["template_name"] == "Win back" and after["templates"][0]["valid_until"] is None
    assert after["drafts"][0]["offer"] == "20% off" and "Your 20% off is" in after["drafts"][0]["body"]
    answer(admin, run, 106)
    assert reject_all(admin, run)["drafts"][0]["email_status"] == "sent" and "20% off" in mail.sent[0]["body"]


def test_run_that_never_began_still_has_its_template(shop, llm, admin, db):
    """The server stopped right after the run was saved, and then the template was changed."""
    plan = runs.make_plan(CHRISTMAS, "high")
    db.add(AgentRun(run_id="early", started_by="terminal", started_at=sending._now(), active=1, plan=json.dumps(plan)))
    db.commit()
    admin.post(f"/agent/templates/{CHRISTMAS}", json=fields())
    assert admin.get("/agent/runs/early").json()["template_name"] == "Christmas special"
    admin.post("/agent/runs/early/continue")
    run = wait(admin, "early")
    assert [(d["customer_id"], d["offer"]) for d in run["drafts"]] == [(106, "25% off"), (105, "25% off")]


# --- The last valid day ---

def test_last_day(monkeypatch):
    on_day(monkeypatch, "2026-12-25")
    assert not offers.is_expired("2026-12-25") and not offers.is_expired(None)
    on_day(monkeypatch, "2026-12-26")
    assert offers.is_expired("2026-12-25")


def test_expired_template_is_refused(shop, llm, admin, monkeypatch):
    on_day(monkeypatch, "2026-12-26")
    response = begin(admin, CHRISTMAS)
    assert response.status_code == 409 and "expired" in response.json()["detail"]
    assert admin.get("/agent/runs").json()["runs"] == [] and llm.calls == []
    assert admin.get("/agent/templates").json()["templates"][1]["expired"] is True
    copy = admin.post(f"/agent/templates/{CHRISTMAS}/copy").json()  # to give it a new day
    assert copy["expired"] is True and begin(admin, copy["template_id"]).status_code == 409


def test_offer_that_expires_during_the_run_is_not_approved_or_sent(shop, llm, mail, admin, monkeypatch):
    run = start_with(admin, CHRISTMAS)
    answer(admin, run, 106)
    on_day(monkeypatch, "2026-12-26")
    refused = answer(admin, run, 105)
    assert refused.status_code == 400 and "expired" in refused.json()["detail"]
    assert admin.get(f"/agent/runs/{run['run_id']}").json()["drafts"][0]["offer_expired"] is True
    done = reject_all(admin, run)
    assert (done["drafts"][0]["email_status"], done["drafts"][0]["email_reason"]) == ("skipped", "the offer has expired")
    assert mail.sent == []


# --- The LLM and the offer ---

def test_llm_never_sees_the_offer_or_the_day(shop, llm, admin):
    """Also not in a redraft, where the problems of the first draft are sent back."""
    bad = {"subject": "Take 25% off", "message": "Here is 70% off, valid until 25 December 2026. Free delivery too."}
    llm.replies = [json.dumps(bad)]
    run = start_with(admin, CHRISTMAS)
    assert len(llm.calls) == 10 and all(d["problems"] for d in run["drafts"])
    for call in llm.calls:
        first, _, feedback = call["messages"][0]["content"].partition("\n\n")
        assert set(json.loads(first)) == {"buyer_type", "days_quiet", "occasion", "theme_note"}
        for own in (r"\b15\s?%", r"\b50\s?%", "is already on your account"):
            assert not re.search(own, call["system_prompt"] + first + feedback)
        assert "2026" not in call["system_prompt"] + first
    assert "merry Christmas" in llm.calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("offer", [percent(30), percent(10), delivery(50), money(10, 40)])
def test_code_writes_the_offer_and_the_check_accepts_it(offer):
    body = build_body(GOOD["message"], offer, "2026-12-25")
    assert body.count(offer_line(offer)) == 1 and "\n\nValid until 25 December 2026.\n\n" in body
    for days in (25, 50, 40, 281):  # numbers in the offer or the date are not a number of days
        assert check_draft(GOOD["subject"], GOOD["message"], "regular", days, body, offer, "2026-12-25") == []
    assert check_draft(f"Your {offer_text(offer)}", GOOD["message"], "regular", 281, body, offer, "2026-12-25") == []


@pytest.mark.parametrize("own, written", [
    (percent(30), "50% off"), (percent(30), "130% off"), (percent(30), "3% off"), (percent(30), "up to 30% off"),
    (percent(30), "30% off and free delivery above $50"), (percent(30), "$30 off"),
    (delivery(50), "free delivery"), (delivery(50), "free delivery above $5"), (delivery(50), "free delivery above $500"),
    (money(10, 40), "$10 off"), (money(10, 40), "$110 off above $40"), (money(10, 40), "10% off"),
])
def test_another_offer_is_refused(own, written):
    body = build_body(GOOD["message"], own).replace("The shop team", f"Your {written}. The shop team")
    assert any("an offer other than" in p for p in check_draft(GOOD["subject"], GOOD["message"], "regular", 281, body, own))
    wrong_line = body.replace(offer_line(own), "")
    assert any("offer line must appear" in p for p in check_draft(GOOD["subject"], GOOD["message"], "regular", 281, wrong_line, own))


def test_another_last_day_is_refused():
    def problems(body, day="2026-12-25"):
        return check_draft(GOOD["subject"], GOOD["message"], "regular", 281, body, percent(30), day)

    right = build_body(GOOD["message"], percent(30), "2026-12-25")
    assert problems(right) == []
    for body in (right.replace("25 December", "31 December"), build_body(GOOD["message"], percent(30)),
                 right.replace("Valid until 25 December 2026.", "Valid until 25 December 2026. Valid until 31 December 2026.")):
        assert problems(body) != []
    assert any("pressure" in p for p in problems(right, None))  # this offer has no last day


# --- The tone ---

def test_tone_follows_the_days(big_shop, llm, admin):
    start_with(admin, WIN_BACK)
    kinds = {json.loads(c["messages"][0]["content"])["days_quiet"]:
             "win-back" if drafting.WIN_BACK in c["system_prompt"] else "hello" if drafting.HELLO in c["system_prompt"]
             else None for c in llm.calls}
    assert kinds == {300: "win-back", 180: "win-back", 90: "hello", 91: "win-back"}


def test_missing_words_only_after_90_days(big_shop, llm, admin):
    llm.replies = [json.dumps(MISS)]
    run = start_with(admin, WIN_BACK)
    assert {d["days_quiet"]: bool(d["problems"]) for d in run["drafts"]} == {300: False, 180: False, 90: True, 91: False}
    assert "miss" in run["drafts"][2]["problems"][0]


@pytest.mark.parametrize("sentence", [
    "We miss you.", "You were missed.", "It has been a while.", "It has been a long time.", "Please come back.",
    "Welcome back to us.", "We hope you return.", "We want to see you back here.",
])
def test_words_that_are_no_greeting(sentence):
    message = f"{GOOD['message']} {sentence}"
    assert any("not long ago" in p for p in check_draft(GOOD["subject"], message, "regular", 60, hello=True))
    assert any("not long ago" in p for p in check_draft(sentence, GOOD["message"], "regular", 60, hello=True))


@pytest.mark.parametrize("kind", ["one_time", "occasional", "regular"])
def test_fixed_texts_pass(kind):
    assert check_draft(**drafting.HELLO_TEMPLATES[kind], buyer_type=kind, days_quiet=60, hello=True) == []


@pytest.mark.parametrize("message", [
    "We wish you a merry Christmas with your family. Thank you for shopping with us.",
    "Season's greetings from all of us. Thank you for shopping with us, and a happy New Year.",
    "We hope the festive season is kind to you. Thank you for shopping with us.",
])
def test_christmas_wishes_pass(message):
    assert check_draft("Merry Christmas from the shop", message, "regular", 60, hello=True) == []


# --- Runs from before there were templates ---

def old_state(run_file, run_id="older", days=60):
    """Saved like the old version did: no template, audience, group or offer."""
    customers = [{"customer_id": n, "days_quiet": days, "orders": 6, "buyer_type": "regular"} for n in (106, 105)]
    drafts = [{"customer_id": c["customer_id"], **MISS, "body": build_body(MISS["message"]), "source": "llm",
               "provider": "Gemini", "attempts": 1} for c in customers]
    state = {k: v for k, v in EMPTY_STATE.items() if k not in ("template", "audience")}
    with sqlite_checkpointer(run_file) as saver:
        graph = build_graph(saver)
        graph.update_state(run_config(run_id), {**state, "customers": customers, "drafts": drafts}, as_node="check")
        graph.invoke(None, run_config(run_id))
        assert "template" not in graph.get_state(run_config(run_id)).values


def test_old_run_opens_and_can_be_finished(shop, mail, admin, db, run_file):
    old_state(run_file)
    db.add(AgentRun(run_id="older", started_by="terminal", started_at=sending._now(), active=1))
    db.commit()
    run = admin.get("/agent/runs/older").json()
    assert (run["status"], run["template_name"], run["templates"], run["audience"]) == ("waiting", None, [], "all")
    assert [(d["group"], d["offer"], d["problems"]) for d in run["drafts"]] == [(None, "10% off", [])] * 2
    assert answer(admin, run, 106, "edit", subject="We have missed you").json()["drafts"][0]["problems"] == []
    answer(admin, run, 106)
    done = reject_all(admin, run)
    assert done["drafts"][0]["email_status"] == "sent" and "Your 10% off is" in mail.sent[0]["body"]
    assert admin.get("/agent/runs").json()["runs"][0]["template_name"] is None


def test_new_column_and_table_in_an_old_database(admin):
    with database.engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE agent_runs DROP COLUMN plan")
        connection.exec_driver_sql("INSERT INTO agent_runs (run_id, started_by, started_at) "
                                   "VALUES ('old', 'terminal', '2026-12-01 10:00:00')")
        connection.exec_driver_sql("DROP TABLE offer_templates")
    from agent.tables import prepare_tables
    prepare_tables()
    prepare_tables()
    assert len(admin.get("/agent/templates").json()["templates"]) == 2
    assert [r["run_id"] for r in admin.get("/agent/runs").json()["runs"]] == ["old"]


# --- The terminal ---

def terminal(monkeypatch, *args, typed=("q",)):
    keys = iter(typed)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(keys))
    monkeypatch.setattr(sys, "argv", ["run_agent.py", *args])
    run_agent.main()


def test_terminal_uses_win_back_if_nothing_is_said(shop, llm, admin, monkeypatch, capsys):
    terminal(monkeypatch)
    out = capsys.readouterr().out
    assert "Template: Win back" in out and "Group: high. Offer: 20% off" in out
    [run] = admin.get("/agent/runs").json()["runs"]
    assert run["template_name"] == "Win back"
    terminal(monkeypatch, "--resume", run["run_id"])
    assert "Offer: 20% off" in capsys.readouterr().out


def test_terminal_with_a_template_and_audience(shop, llm, admin, monkeypatch, capsys):
    terminal(monkeypatch, "--template", "christmas special", "--audience", "other")
    assert "Offer: 15% off, valid until 2026-12-25" in capsys.readouterr().out
    run = admin.get("/agent/runs").json()["runs"][0]
    on_day(monkeypatch, "2026-12-26")
    terminal(monkeypatch, "--resume", run["run_id"], typed=["a", "r", "too late", "q"])
    assert "expired" in capsys.readouterr().out
    assert admin.get(f"/agent/runs/{run['run_id']}").json()["decided_count"] == 1


def test_terminal_refuses_what_the_api_refuses(shop, llm, admin, monkeypatch, capsys):
    on_day(monkeypatch, "2026-12-26")
    with pytest.raises(SystemExit, match="expired"):
        terminal(monkeypatch, "--template", "2")
    with pytest.raises(SystemExit, match='You can use: 1 "Win back"'):
        terminal(monkeypatch, "--template", "nope")
    with pytest.raises(SystemExit):
        terminal(monkeypatch, "--resume", "x", "--template", "1")
    assert admin.get("/agent/runs").json()["runs"] == []


def test_graph_does_not_approve_an_expired_offer(shop, llm, monkeypatch):
    graph, config = build_graph(InMemorySaver()), run_config("x")
    graph.invoke(runs.make_plan(CHRISTMAS, "all"), config)
    on_day(monkeypatch, "2026-12-26")
    graph.invoke(Command(resume={"action": "approve"}), config)
    assert graph.get_state(config).values["decisions"] == [] and OLD_OFFER["percent"] == 10 and FIRST
