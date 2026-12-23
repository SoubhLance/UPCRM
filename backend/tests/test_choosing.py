"""Choosing customers and templates, writing a draft again, and the simple explanations. With a fake LLM."""
import json
import re
import threading
from datetime import timedelta

import pytest

import database
from agent import drafting, nodes, runs, sending
from agent.checks import check_email
from agent.explain import explain
from agent.graph import EMPTY_STATE, build_graph, run_config, sqlite_checkpointer
from models import AgentEmail, AgentRun
from test_agent import GOOD, llm, mail, shop  # noqa: F401
from test_offers import CHRISTMAS, WIN_BACK, before_christmas, big_shop, fields, on_day, old_state, percent  # noqa: F401
from test_winback_api import answer, begin, start, wait

OTHER = {"subject": "A kind hello from the shop", "message": "Thank you for shopping with us. We wish you a lovely day."}


def choose(admin, *pairs):
    body = {"customers": [{"customer_id": number, "template_id": template} for number, template in pairs]}
    return admin.post("/agent/runs", json=body)


def start_chosen(admin, *pairs):
    response = choose(admin, *pairs)
    assert response.status_code == 202, response.text
    return wait(admin, response.json()["run_id"])


def rewrite(admin, run, number, action="write_again", **more):
    response = answer(admin, run, number, action, **more)
    assert response.status_code == 200, response.text
    return wait(admin, run["run_id"])


def by_id(run):
    return {d["customer_id"]: d for d in run["drafts"]}


# --- Choosing ---

def test_two_customers_with_different_templates_get_the_right_offers(big_shop, llm, mail, admin):
    run = start_chosen(admin, (201, CHRISTMAS), (209, WIN_BACK))
    assert run["audience"] == "chosen" and run["template_name"] == "Christmas special, Win back"
    assert [t["name"] for t in run["templates"]] == ["Christmas special", "Win back"]
    assert [(d["customer_id"], d["group"], d["offer"], d["template_name"], d["valid_until"]) for d in run["drafts"]] == [
        (201, "other", "15% off", "Christmas special", "2026-12-25"), (209, "critical", "30% off", "Win back", None)]
    first, second = (d["body"] for d in run["drafts"])
    assert "Your 15% off is" in first and "Valid until 25 December 2026." in first
    assert "Your 30% off is" in second and "Valid until" not in second
    occasions = [json.loads(c["messages"][0]["content"])["occasion"] for c in llm.calls]
    assert occasions == ["Christmas", "A friendly hello"]
    for number in (201, 209):
        answer(admin, run, number)
    assert wait(admin, run["run_id"])["summary"]["sent"] == 2
    assert "15% off" in mail.sent[0]["body"] and "30% off" in mail.sent[1]["body"]


def test_recently_emailed_customers_are_refused_and_marked(shop, llm, admin):
    customer = {"customer_id": 106, "buyer_type": "regular"}
    sending._save("old", customer, "approved", "sent", "")
    listed = {c["customer_id"]: c["recently_emailed"] for c in admin.get("/agent/at-risk").json()["customers"]}
    assert listed[106] is True and listed[105] is False
    refused = choose(admin, (105, WIN_BACK), (106, WIN_BACK))
    assert refused.status_code == 409 and "30 days" in refused.json()["detail"] and "106" in refused.json()["detail"]
    assert admin.get("/agent/runs").json()["runs"] == [] and llm.calls == []
    with database.SessionLocal() as db:
        db.query(AgentEmail).update({"time": sending._now() - timedelta(days=31)})
        db.commit()
    assert choose(admin, (106, WIN_BACK)).status_code == 202


def test_an_email_after_the_choice_still_blocks(shop, llm, mail, admin):
    run = start_chosen(admin, (106, WIN_BACK))
    sending._save("another", {"customer_id": 106, "buyer_type": "regular"}, "approved", "sent", "")
    answer(admin, run, 106)
    done = wait(admin, run["run_id"])
    assert done["drafts"][0]["email_status"] == "skipped" and mail.sent == []


def test_choices_that_are_refused(big_shop, llm, admin, monkeypatch):
    page = admin.get("/agent/at-risk").json()
    assert page["max_chosen"] == 5
    six = choose(admin, *[(n, WIN_BACK) for n in range(201, 207)])
    assert six.status_code == 422 and "1 to 5" in six.json()["detail"][0]["msg"]
    assert choose(admin).status_code == 422
    assert "more than once" in choose(admin, (201, 1), (201, 2)).json()["detail"][0]["msg"]
    assert choose(admin, (999, WIN_BACK)).status_code == 400
    assert choose(admin, (201, 99)).status_code == 404
    one = [{"customer_id": 201, "template_id": 1}]
    for body in ({}, {"template_id": 1, "customers": one}, {"audience": "high", "customers": one}):
        assert admin.post("/agent/runs", json=body).status_code == 422, body
    with pytest.raises(runs.BadAnswer):  # also without the API
        runs.make_chosen_plan({n: WIN_BACK for n in range(201, 207)})
    on_day(monkeypatch, "2026-12-26")
    assert "expired" in choose(admin, (201, WIN_BACK), (202, CHRISTMAS)).json()["detail"]
    assert admin.get("/agent/runs").json()["runs"] == [] and llm.calls == []


def test_only_one_run_also_with_chosen_customers(shop, llm, admin):
    start(admin)
    assert choose(admin, (106, WIN_BACK)).status_code == 409


def test_later_edits_do_not_change_chosen_templates(big_shop, llm, admin):
    run = start_chosen(admin, (209, WIN_BACK), (208, CHRISTMAS))
    changed = fields(offers={g: percent(1) for g in ("critical", "high", "other")})
    assert admin.post(f"/agent/templates/{WIN_BACK}", json=changed).status_code == 200
    assert admin.get(f"/agent/runs/{run['run_id']}").json()["drafts"] == run["drafts"]


def test_chosen_run_that_never_began_can_be_continued(big_shop, llm, admin, db):
    plan = runs.make_chosen_plan({202: CHRISTMAS})
    db.add(AgentRun(run_id="early", started_by="x", started_at=sending._now(), active=1, plan=json.dumps(plan)))
    db.commit()
    assert admin.get("/agent/runs/early").json()["template_name"] == "Christmas special"
    admin.post("/agent/runs/early/continue")
    assert [(d["customer_id"], d["offer"]) for d in wait(admin, "early")["drafts"]] == [(202, "15% off")]


# --- Change template ---

def test_change_template_leaves_the_others_alone(big_shop, llm, mail, admin):
    run = start_chosen(admin, (209, WIN_BACK), (208, WIN_BACK), (201, WIN_BACK))
    llm.replies = [json.dumps(OTHER)]
    after = rewrite(admin, run, 209, "change_template", template_id=CHRISTMAS)
    before, now = by_id(run), by_id(after)
    assert now[208] == before[208] and now[201] == before[201]
    assert (now[209]["offer"], now[209]["template_name"], now[209]["subject"]) == (
        "50% off", "Christmas special", OTHER["subject"])
    assert now[209]["body"].count("Your 50% off is") == 1 and "30% off" not in now[209]["body"]
    assert "Valid until 25 December 2026." in now[209]["body"] and now[209]["rewrites_left"] == 2
    # Nothing was decided or sent
    assert after["status"] == "waiting" and after["current_customer_id"] == 209 and after["decided_count"] == 0
    assert mail.sent == [] and len(llm.calls) == 4
    for number in (209, 208, 201):
        answer(admin, run, number)
    wait(admin, run["run_id"])
    assert "50% off" in mail.sent[0]["body"] and "20% off" in mail.sent[1]["body"]


def test_change_template_that_is_not_allowed(big_shop, llm, admin, monkeypatch):
    run = start_chosen(admin, (209, WIN_BACK), (208, WIN_BACK))
    assert answer(admin, run, 208, "change_template", template_id=CHRISTMAS).status_code == 409  # not its turn
    assert answer(admin, run, 209, "change_template", template_id=99).status_code == 404
    admin.post(f"/agent/templates/{CHRISTMAS}/archive")
    assert answer(admin, run, 209, "change_template", template_id=CHRISTMAS).status_code == 409
    answer(admin, run, 209)
    assert answer(admin, run, 209, "change_template", template_id=WIN_BACK).status_code == 409  # already answered
    assert len(llm.calls) == 2


def test_another_template_rescues_an_expired_offer(big_shop, llm, admin, monkeypatch):
    run = start_chosen(admin, (209, CHRISTMAS), (208, CHRISTMAS))
    on_day(monkeypatch, "2026-12-26")
    assert answer(admin, run, 209).status_code == 400
    after = rewrite(admin, run, 209, "change_template", template_id=WIN_BACK)
    assert [d["offer_expired"] for d in after["drafts"]] == [False, True]
    assert answer(admin, run, 209).status_code == 200


# --- Write again ---

def test_ai_can_write_a_draft_again_three_times(shop, llm, mail, admin):
    run = start(admin)
    assert run["drafts"][0]["rewrites_left"] == 3
    llm.replies = [json.dumps(OTHER)]
    for left in (2, 1, 0):
        after = rewrite(admin, run, 106)
        assert after["drafts"][0]["rewrites_left"] == left and after["drafts"][0]["message"] == OTHER["message"]
    refused = answer(admin, run, 106, "write_again")
    assert refused.status_code == 400 and len(llm.calls) == 5 + 3
    # Another template would be a fourth text of the AI, so it gets the standard text
    after = rewrite(admin, run, 106, "change_template", template_id=CHRISTMAS)
    assert after["drafts"][0]["source"] == "standard" and after["drafts"][0]["offer"] == "25% off"
    assert len(llm.calls) == 8 and after["decided_count"] == 0 and mail.sent == []
    assert after["drafts"][1:] == run["drafts"][1:]


def test_an_edit_does_not_give_new_rewrites(shop, llm, admin):
    run = start(admin)
    rewrite(admin, run, 106)
    after = answer(admin, run, 106, "edit", subject="We would like to see you").json()
    assert after["drafts"][0]["rewrites_left"] == 2


def test_standard_text(shop, llm, admin):
    run = start(admin)
    after = rewrite(admin, run, 106, "standard_text")
    first = after["drafts"][0]
    assert first["message"] == drafting.HELLO_TEMPLATES["regular"]["message"] and first["source"] == "standard"
    assert first["problems"] == [] and first["rewrites_left"] == 3 and "Your 20% off is" in first["body"]
    assert len(llm.calls) == 5 and after["current_customer_id"] == 106


def test_rewriting_the_last_draft_sends_nothing(shop, llm, mail, admin):
    run = start_chosen(admin, (106, WIN_BACK), (105, WIN_BACK))
    answer(admin, run, 106)
    for action in ("write_again", "standard_text"):
        after = rewrite(admin, run, 105, action)
        assert after["status"] == "waiting" and after["decided_count"] == 1
    after = rewrite(admin, run, 105, "change_template", template_id=CHRISTMAS)
    assert after["decided_count"] == 1 and after["current_customer_id"] == 105 and mail.sent == []


def test_llm_that_fails_gives_the_standard_text(shop, llm, admin):
    run = start(admin)
    llm.replies = [RuntimeError("busy")]
    after = rewrite(admin, run, 106)
    assert after["drafts"][0]["source"] == "template" and after["drafts"][0]["rewrites_left"] == 2


def test_llm_never_gets_an_offer_or_what_a_person_typed(big_shop, llm, admin):
    run = start_chosen(admin, (209, WIN_BACK))
    typed = "Take your 30% off or $30 off now. It ends on 25 December, shop.com."
    assert answer(admin, run, 209, "edit", message=typed).json()["drafts"][0]["problems"]
    rewrite(admin, run, 209)
    llm.replies = [json.dumps({"subject": "Hello", "message": "Thank you for the recent order. See you soon."})]
    bad = rewrite(admin, run, 209)
    assert bad["drafts"][0]["problems"]
    rewrite(admin, run, 209)  # now the LLM is told about its own mistake
    requests = [c["messages"][0]["content"] for c in llm.calls]
    assert "different way" in requests[1] and "recent" in requests[3]
    for sent in requests:
        assert not re.search(r"\b30\b|%|\$|december|shop\.com|209", sent, re.I), sent


def test_buttons_wait_while_a_draft_is_written(shop, llm, admin, monkeypatch):
    run = start(admin)
    ready, real = threading.Event(), nodes.write_emails
    monkeypatch.setattr(nodes, "write_emails", lambda *args: ready.wait(10) and real(*args))
    monkeypatch.setattr(runs, "ANSWER_WAIT", 0.5)
    try:
        working = answer(admin, run, 106, "write_again").json()
        assert working["status"] == "working" and working["rewriting_customer_id"] == 106
        monkeypatch.setattr(runs, "LOCK_WAIT", 0.1)
        for action, more in (("approve", {}), ("write_again", {}), ("standard_text", {})):
            assert answer(admin, run, 106, action, **more).status_code == 409
    finally:
        ready.set()
    after = wait(admin, run["run_id"])
    assert after["rewriting_customer_id"] is None and after["decided_count"] == 0


def test_run_that_stops_while_writing_can_be_continued(shop, llm, mail, admin, monkeypatch):
    run = start(admin)
    real = nodes.write_emails

    def crash(*args):
        raise RuntimeError("the server stopped")

    monkeypatch.setattr(nodes, "write_emails", crash)
    assert rewrite(admin, run, 106, "change_template", template_id=CHRISTMAS)["status"] == "stopped"
    monkeypatch.setattr(nodes, "write_emails", real)
    assert admin.post(f"/agent/runs/{run['run_id']}/continue").status_code == 202
    after = wait(admin, run["run_id"])
    assert after["status"] == "waiting" and after["drafts"][0]["offer"] == "25% off" and mail.sent == []


# --- The explanations ---

REGULAR_64 = {"customer_id": 1, "days_quiet": 64, "orders": 6, "buyer_type": "regular", "group": "high"}


def template(offer=20):
    return {"template_id": 1, "name": "x", "occasion": "x", "theme_note": "", "valid_until": None,
            "offers": {g: percent(offer) for g in ("critical", "high", "other")}}


def explained(message, subject=GOOD["subject"], customer=REGULAR_64):
    draft = drafting.make_email(subject, message, percent(20))
    found = explain(draft, customer, template())
    assert bool(found) == bool(check_email(draft, customer, template()))
    return found


def test_a_problem_word_is_marked_and_explained():
    message = "Thank you for shopping with us recently. We wish you a lovely day."
    [issue] = explained(message)
    assert issue["word"] == "recently"
    assert issue["text"] == "this customer has been quiet for 64 days. Remove this word."
    [place] = issue["places"]
    assert place["field"] == "message" and message[place["start"]:place["end"]] == "recently"


@pytest.mark.parametrize("sentence, word", [
    ("We have a sale.", "sale"), ("Take 30% off.", "30%"), ("Hurry.", "Hurry"), ("Write to us.", "Write to"),
    ("Mail a@b.test.", "a@b.test"), ("We miss you.", "miss"), ("You <b>are great.", "<"), ("Truly yours.", "Truly"),
    ("See our new range.", "range"), ("Call 0123 456 789.", "0123 456 789"), ("After 64 days we wrote.", "64"),
])
def test_every_kind_of_word_is_found(sentence, word):
    message = f"\U0001f600 Thank you  for shopping\nwith us. {sentence}"
    found = [i for i in explained(message) if i["word"] == word]
    assert found, explained(message)
    units = message.encode("utf-16-le")
    place = found[0]["places"][0]
    assert units[place["start"] * 2:place["end"] * 2].decode("utf-16-le") == word


def test_own_offer_is_marked_with_its_number_and_the_list_follows_the_text():
    found = explained("Hurry, take 20% off. Thank you for shopping with us recently.")
    assert [i["word"] for i in found] == ["Hurry", "20%", "recently"]


def test_marks_never_lie_inside_each_other():
    found = explained("Take 30% off today. Hurry, the 30% off sale ends soon.", subject="A sale")
    places = [(p["field"], p["start"], p["end"]) for i in found for p in i["places"]]
    assert len(places) == len(set(places)) and "%" not in [i["word"] for i in found]
    assert ("subject", "sale") not in [(p["field"], i["word"]) for i in found for p in i["places"]]  # only the message rule


@pytest.mark.parametrize("text", ["week.hello", "week.We", "Christmas.Thank"])
def test_missing_space_is_explained_and_still_refused(text):
    [issue] = explained(f"Thank you for shopping with us. Have a good {text} you all.")
    assert issue["word"] == text and issue["text"] == "Add a space after the full stop."


@pytest.mark.parametrize("text", [
    "shop.com", "example.co.uk", "www.week.hello", "https://week.hello", "week.hello/offer", "my-shop.store", "SHOP.COM",
    "bit.ly", "Shop.IT", "week.hello.com",
])
def test_real_links_are_still_links(text):
    found = explained(f"Thank you for shopping with us. Please look at {text} for more.")
    assert any("links are not allowed" in i["text"] for i in found), found
    assert not any("Add a space" in i["text"] for i in found)


def test_problems_without_a_word():
    assert any("too short" in i["text"] for i in explained("Hi. Yes."))
    [issue] = explained("Thank you for shopping with us. We wish you a lovely day")
    assert "full stop" in issue["text"] and issue["places"] == []
    assert explained("") and explained(GOOD["message"], subject="")


def test_check_while_typing_uses_the_same_rules_and_saves_nothing(shop, llm, admin):
    run = start(admin)
    path = f"/agent/runs/{run['run_id']}"
    text = {"subject": GOOD["subject"], "message": "Thank you for the recent order. See you soon in the shop."}
    live = admin.post(f"{path}/check", json={"customer_id": 106, **text}).json()
    assert [i["word"] for i in live["issues"]] == ["recent"] and live["dry_run"] is True
    assert admin.get(path).json() == run
    saved = answer(admin, run, 106, "edit", **text).json()["drafts"][0]
    assert saved["issues"] == live["issues"] and len(saved["problems"]) == 1
    assert admin.post(f"{path}/check", json={"customer_id": 106, **GOOD}).json()["issues"] == []
    assert admin.post(f"{path}/check", json={"customer_id": 1, **GOOD}).status_code == 404
    assert admin.post("/agent/runs/nope/check", json={"customer_id": 106, **GOOD}).status_code == 404


# --- Older runs ---

def stage_8a_state(run_file):
    """Saved before every customer had a template: there is one for the whole run."""
    copy = {"template_id": 1, "name": "Win back", "occasion": "A friendly hello", "theme_note": "", "valid_until": None,
            "offers": {"critical": percent(30), "high": percent(20), "other": percent(10)}}
    state = {k: v for k, v in EMPTY_STATE.items() if k != "rewrite"}
    customers = [{**REGULAR_64, "customer_id": n} for n in (106, 105)]
    drafts = [{"customer_id": c["customer_id"], **drafting.make_email(**GOOD, offer=percent(20)), "source": "llm",
               "provider": "Gemini", "attempts": 1} for c in customers]
    with sqlite_checkpointer(run_file) as saver:
        graph = build_graph(saver)
        graph.update_state(run_config("older"), {**state, "template": copy, "customers": customers, "drafts": drafts},
                           as_node="check")
        graph.invoke(None, run_config("older"))


def test_run_with_one_template_for_everyone_still_works(shop, llm, mail, admin, db, run_file):
    stage_8a_state(run_file)
    db.add(AgentRun(run_id="older", started_by="terminal", started_at=sending._now(), active=1))
    db.commit()
    run = admin.get("/agent/runs/older").json()
    assert run["status"] == "waiting" and run["template_name"] == "Win back"
    assert [(d["offer"], d["template_name"], d["problems"], d["rewrites_left"]) for d in run["drafts"]] == [
        ("20% off", "Win back", [], 3)] * 2
    after = rewrite(admin, run, 106, "change_template", template_id=CHRISTMAS)
    assert [d["offer"] for d in after["drafts"]] == ["25% off", "20% off"]
    for number in (106, 105):
        answer(admin, run, number)
    assert wait(admin, "older")["status"] == "finished"
    assert "25% off" in mail.sent[0]["body"] and "20% off" in mail.sent[1]["body"]


def test_run_from_before_templates_can_be_rewritten_but_has_no_template(shop, llm, admin, db, run_file):
    old_state(run_file)
    db.add(AgentRun(run_id="older", started_by="terminal", started_at=sending._now(), active=1))
    db.commit()
    run = admin.get("/agent/runs/older").json()
    assert answer(admin, run, 106, "change_template", template_id=CHRISTMAS).status_code == 400
    after = rewrite(admin, run, 106)
    assert after["drafts"][0]["message"] == GOOD["message"] and "Your 10% off is" in after["drafts"][0]["body"]
    assert "occasion" not in llm.calls[0]["messages"][0]["content"]


def test_quick_way_still_takes_the_top_five(big_shop, llm, admin):
    run = wait(admin, begin(admin, WIN_BACK).json()["run_id"])
    assert [d["customer_id"] for d in run["drafts"]] == [209, 208, 207, 206, 205]
    assert {d["template_name"] for d in run["drafts"]} == {"Win back"}
