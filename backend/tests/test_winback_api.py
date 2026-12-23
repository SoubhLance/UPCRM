"""The win-back API, with the made-up shop, fake LLM and fake mail from test_agent.py."""
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from langgraph.types import Command
from sqlalchemy import inspect, text

import database
from agent import nodes, run_agent, runs, sending
from agent.groups import risk_levels
from agent.graph import build_graph, run_config, sqlite_checkpointer
from models import AgentEmail, AgentRun
from test_agent import FIRST, GOOD, SECOND, llm, mail, shop  # noqa: F401

ADMIN_ID = runs.admin_id("admin@example.com")


def wait(admin, run_id):
    """Ask for the run until the background work is done."""
    for _ in range(200):
        run = admin.get(f"/agent/runs/{run_id}").json()
        if run["status"] != "working":
            return run
        time.sleep(0.05)
    pytest.fail("the run is still working")


def begin(admin, template_id=1, audience="all"):
    """Template 1 is "Win back"."""
    return admin.post("/agent/runs", json={"template_id": template_id, "audience": audience})


def start(admin):
    response = begin(admin)
    assert response.status_code == 202, response.text
    return wait(admin, response.json()["run_id"])


def answer(admin, run, customer_id, action="approve", **more):
    return admin.post(f"/agent/runs/{run['run_id']}/answer",
                      json={"customer_id": customer_id, "action": action, **more})


def reject_all(admin, run):
    for d in admin.get(f"/agent/runs/{run['run_id']}").json()["drafts"]:
        if d["decision"] is None:
            assert answer(admin, run, d["customer_id"], "reject", reason="no").status_code == 200
    return wait(admin, run["run_id"])


def saved_emails():
    with database.SessionLocal() as db:
        return {r.customer_id: r for r in db.query(AgentEmail)}


@pytest.mark.parametrize("method, path", [
    ("GET", "/agent/at-risk"), ("GET", "/agent/runs"), ("GET", "/agent/runs/x"), ("POST", "/agent/runs"),
    ("POST", "/agent/runs/x/answer"), ("POST", "/agent/runs/x/continue"),
    ("POST", "/agent/runs/x/cancel"),
])
def test_only_an_admin_gets_in(viewer, client, method, path):
    assert viewer.request(method, path).status_code == 403
    assert client.request(method, path).status_code == 401


def test_at_risk_list(shop, admin):
    old = {"customer_id": 106, "buyer_type": "regular"}
    sending._save("a", old, "approved", "dry_run", "")
    sending._save("b", old, "approved", "sent", "")
    page = admin.get("/agent/at-risk").json()
    assert page["dry_run"] is True and page["total"] == 6  # 107 returned everything
    assert page["customers"][0] == {"customer_id": 106, "risk": "high", "group": "high", "days_quiet": 60, "orders": 6,
                                    "buyer_type": "regular", "last_email_status": "sent", "recently_emailed": True}
    assert page["customers"][1]["last_email_status"] is None
    assert [c["risk"] for c in page["customers"]] == ["high", "high", "medium", "medium", "low", "low"]
    low = admin.get("/agent/at-risk", params={"risk": "low", "limit": 1, "offset": 1}).json()
    assert low["total"] == 2 and [c["customer_id"] for c in low["customers"]] == [101]
    assert admin.get("/agent/at-risk", params={"risk": "huge"}).status_code == 422


def test_equal_scores_get_the_same_risk():
    assert len(set(risk_levels(pd.Series([0.9] * 5)))) == 1


def test_at_risk_without_data_is_a_clear_error(shop, admin, monkeypatch, tmp_path):
    monkeypatch.setattr(nodes, "RETAIL_TEST", tmp_path / "missing.csv")
    response = admin.get("/agent/at-risk")
    assert response.status_code == 503 and "missing.csv" not in response.text


def test_a_whole_run(shop, llm, mail, admin):
    run = start(admin)
    assert run["status"] == "waiting" and run["dry_run"] is True and run["started_by"] == ADMIN_ID
    assert [d["customer_id"] for d in run["drafts"]] == [106, 105, 104, 103, 102]
    assert run["current_customer_id"] == 106 and run["drafts"][0]["subject"] == GOOD["subject"]

    after = answer(admin, run, 106).json()
    assert after["current_customer_id"] == 105 and after["drafts"][0]["decision"] == "approved"
    answer(admin, run, 105, "reject", reason="not now")
    done = reject_all(admin, run)
    assert done["status"] == "finished" and done["current_customer_id"] is None
    assert done["summary"]["sent"] == 1 and done["summary"]["rejected"] == 4
    assert done["drafts"][0]["email_status"] == "sent" and done["drafts"][1]["reject_reason"] == "not now"
    assert len(mail.sent) == 1 and len(llm.calls) == 5

    assert {r.decided_by for r in saved_emails().values()} == {ADMIN_ID} and len(saved_emails()) == 5
    listed = admin.get("/agent/runs").json()
    assert listed["dry_run"] is True
    assert [(r["run_id"], r["status"], r["decided_count"]) for r in listed["runs"]] == [
        (run["run_id"], "finished", 5)]
    assert start(admin)["run_id"] != run["run_id"]  # finished, so the next one may start


def test_dry_run_is_reported_and_sends_nothing(shop, llm, smtp, admin, monkeypatch):
    monkeypatch.setenv("TEST_EMAILS", FIRST)
    run = start(admin)
    assert answer(admin, run, 106).json()["dry_run"] is True
    assert reject_all(admin, run)["drafts"][0]["email_status"] == "dry_run" and smtp == []
    monkeypatch.setenv("DRY_RUN", "false")
    for path in ("/agent/at-risk", "/agent/runs", f"/agent/runs/{run['run_id']}"):
        assert admin.get(path).json()["dry_run"] is False


def test_only_one_active_run(shop, llm, admin):
    run = start(admin)
    response = begin(admin)
    assert response.status_code == 409 and run["run_id"] in response.json()["detail"]
    reject_all(admin, run)
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: begin(admin), range(4)))
    assert codes == [202, 409, 409, 409]


def test_run_finished_in_the_terminal_does_not_block(shop, llm, admin, run_file):
    run = start(admin)
    with sqlite_checkpointer(run_file) as saver:
        graph = build_graph(saver)
        for _ in range(5):
            graph.invoke(Command(resume={"action": "reject", "reason": "no"}), run_config(run["run_id"]))
    assert {r.decided_by for r in saved_emails().values()} == {"terminal"}
    assert begin(admin).status_code == 202


def test_start_answers_before_the_drafts_are_ready(shop, llm, admin, monkeypatch):
    ready, real = threading.Event(), nodes.write_emails
    monkeypatch.setattr(nodes, "write_emails", lambda *args: ready.wait(10) and real(*args))
    try:
        response = begin(admin)
        run = response.json()
        assert response.status_code == 202 and run["status"] == "working" and run["drafts"] == []
        assert run["open_in_terminal"] is False  # the API itself is working
        assert answer(admin, run, 106).status_code == 409
        assert admin.post(f"/agent/runs/{run['run_id']}/continue").status_code == 409
    finally:
        ready.set()
    assert wait(admin, run["run_id"])["status"] == "waiting"


def test_a_double_click_never_approves_the_next_draft(shop, llm, admin):
    run = start(admin)
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: answer(admin, run, 106), range(2)))
    assert codes == [200, 409]
    after = wait(admin, run["run_id"])
    assert after["decided_count"] == 1 and after["current_customer_id"] == 105
    assert "already answered" in answer(admin, run, 106).json()["detail"]
    assert answer(admin, run, 104).status_code == 409  # not its turn yet
    assert wait(admin, run["run_id"])["decided_count"] == 1


def test_bad_answers_change_nothing(shop, llm, admin):
    run = start(admin)
    for body in ({"action": "reject"}, {"action": "reject", "reason": "  "}, {"action": "edit"},
                 {"action": "maybe"}, {"action": "edit", "message": " "}):
        assert answer(admin, run, 106, **body).status_code == 422, body
    assert admin.post(f"/agent/runs/{run['run_id']}/answer", json={"action": "approve"}).status_code == 422
    assert answer(admin, {"run_id": "nope"}, 106).status_code == 404
    assert admin.get("/agent/runs/nope").status_code == 404
    assert admin.get(f"/agent/runs/{run['run_id']}").json()["decided_count"] == 0


def test_edit_is_checked_again(shop, llm, admin):
    run = start(admin)
    bad = answer(admin, run, 106, "edit", message="Hurry, this is your last chance. See you soon.").json()
    assert bad["current_customer_id"] == 106 and bad["drafts"][0]["problems"]
    assert answer(admin, run, 106).status_code == 400  # it has problems
    good = answer(admin, run, 106, "edit", subject="We would like to see you", message=GOOD["message"]).json()
    assert good["drafts"][0]["problems"] == [] and good["drafts"][0]["source"] == "edited"
    assert answer(admin, run, 106).json()["current_customer_id"] == 105


def test_stopped_run_can_be_continued(shop, llm, mail, admin):
    run = start(admin)
    mail.crash = True
    answer(admin, run, 106)
    stopped = reject_all(admin, run)
    assert stopped["status"] == "stopped" and begin(admin).status_code == 409
    response = admin.post(f"/agent/runs/{run['run_id']}/continue")
    assert response.status_code == 202
    done = wait(admin, run["run_id"])
    assert done["status"] == "finished" and done["drafts"][0]["email_status"] == "unknown"
    assert len(mail.sent) == 1 and len(llm.calls) == 5  # nothing sent or written twice
    assert admin.post(f"/agent/runs/{run['run_id']}/continue").status_code == 409


def test_run_that_never_began_can_be_continued(shop, llm, admin, db):
    """The server stopped right after the run was saved."""
    db.add(AgentRun(run_id="early", started_by=ADMIN_ID, started_at=sending._now(), active=1))
    db.commit()
    assert admin.get("/agent/runs/early").json()["status"] == "stopped"
    assert admin.post("/agent/runs/early/continue").status_code == 202
    assert wait(admin, "early")["status"] == "waiting"


def test_no_address_or_name_anywhere(shop, llm, mail, admin, run_file, caplog):
    run = start(admin)
    for number in (106, 105, 104, 103, 102):
        answer(admin, run, number)
    wait(admin, run["run_id"])
    assert len(mail.sent) == 2
    seen = "".join(admin.get(p).text for p in ("/agent/at-risk", "/agent/runs", f"/agent/runs/{run['run_id']}"))
    database.engine.dispose()
    files = [run_file.read_bytes(), open(database.engine.url.database, "rb").read()]
    for data in [seen.encode(), caplog.text.encode(), *files]:
        for secret in (FIRST, SECOND, "admin@example.com", "Avery", "Rowan"):
            assert secret.lower().encode() not in data.lower()


def test_column_is_added_to_an_old_table_and_keeps_its_rows():
    columns = [c for c in AgentEmail.__table__.columns.keys() if c != "decided_by"]
    with database.engine.begin() as connection:
        connection.execute(text("ALTER TABLE agent_emails DROP COLUMN decided_by"))
        connection.execute(text(
            "INSERT INTO agent_emails (run_id, customer_id, buyer_type, decision, status, reason, time) "
            "VALUES ('old', 1, 'regular', 'approved', 'sent', '', '2026-12-01 10:00:00')"))
    assert {c["name"] for c in inspect(database.engine).get_columns("agent_emails")} == set(columns)
    for _ in range(2):  # the second time there is nothing to do
        database.add_missing_column(AgentEmail.__table__.c.decided_by)
    row = saved_emails()[1]
    assert (row.run_id, row.status, row.decided_by) == ("old", "sent", None)


# --- Cancel ---

def cancel(admin, run):
    return admin.post(f"/agent/runs/{run['run_id']}/cancel")


def test_cancel_a_waiting_run(shop, llm, mail, admin):
    run = start(admin)
    answer(admin, run, 106)
    answer(admin, run, 105, "reject", reason="no")
    response = cancel(admin, run)
    done = response.json()
    assert response.status_code == 200 and done["status"] == "cancelled" and done["cancelled_by"] == ADMIN_ID
    assert done["current_customer_id"] is None and mail.sent == []
    assert [d["email_status"] for d in done["drafts"]] == ["cancelled", "rejected", None, None, None]
    assert {n: (r.status, r.decided_by) for n, r in saved_emails().items()} == {
        106: ("cancelled", ADMIN_ID), 105: ("rejected", ADMIN_ID)}  # who decided is kept
    assert answer(admin, run, 104).status_code == 409
    assert admin.post(f"/agent/runs/{run['run_id']}/continue").status_code == 409
    assert cancel(admin, run).status_code == 409
    assert admin.get("/agent/runs").json()["runs"][0]["status"] == "cancelled"
    new = start(admin)  # a new run may start, and 106 was not emailed, so it is picked again
    assert new["current_customer_id"] == 106


def test_cancel_a_stopped_run_keeps_the_log(shop, llm, mail, admin, monkeypatch):
    run = start(admin)
    for number in (106, 105, 104, 103):
        answer(admin, run, number)
    real = sending.send_email

    def crash_on_the_second(*args, **kwargs):
        mail.crash = len(mail.sent) == 1
        return real(*args, **kwargs)

    monkeypatch.setattr(sending, "send_email", crash_on_the_second)
    answer(admin, run, 102)
    assert wait(admin, run["run_id"])["status"] == "stopped" and len(mail.sent) == 2
    done = cancel(admin, run).json()
    assert [d["email_status"] for d in done["drafts"]] == ["sent", "unknown", "cancelled", "cancelled", "cancelled"]
    assert len(mail.sent) == 2
    statuses = {c["customer_id"]: c["last_email_status"] for c in admin.get("/agent/at-risk").json()["customers"]}
    assert statuses[106] == "sent" and statuses[105] == "unknown" and statuses[104] is None
    assert start(admin)["current_customer_id"] == 104  # 106 and 105 are not picked again


def test_cancel_is_refused_while_working_or_finished(shop, llm, admin, monkeypatch):
    ready, real = threading.Event(), nodes.write_emails
    monkeypatch.setattr(nodes, "write_emails", lambda *args: ready.wait(10) and real(*args))
    try:
        run = begin(admin).json()
        assert cancel(admin, run).status_code == 409
    finally:
        ready.set()
    reject_all(admin, wait(admin, run["run_id"]))
    assert cancel(admin, run).status_code == 409
    assert cancel(admin, {"run_id": "nope"}).status_code == 404


# --- The terminal version uses the same rules ---

def terminal(monkeypatch, *args, typed=()):
    """Run run_agent.py with these arguments. typed is what the person types."""
    keys = iter(typed)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(keys))
    monkeypatch.setattr(sys, "argv", ["run_agent.py", *args])
    run_agent.main()


def test_terminal_run_is_in_the_list_and_blocks_the_api(shop, llm, admin, monkeypatch):
    terminal(monkeypatch, typed=["a", "q"])
    [run] = admin.get("/agent/runs").json()["runs"]
    assert (run["started_by"], run["status"], run["decided_count"]) == ("terminal", "waiting", 1)
    assert begin(admin).status_code == 409
    with pytest.raises(SystemExit, match="still active"):  # a second terminal run
        terminal(monkeypatch)
    terminal(monkeypatch, "--resume", run["run_id"], typed=["r", "no"] * 4)
    assert admin.get(f"/agent/runs/{run['run_id']}").json()["status"] == "finished" and len(llm.calls) == 5
    assert start(admin)["status"] == "waiting"


def test_api_run_blocks_the_terminal_but_can_be_resumed_there(shop, llm, admin, monkeypatch):
    run = start(admin)
    with pytest.raises(SystemExit, match=run["run_id"]):
        terminal(monkeypatch)
    terminal(monkeypatch, "--resume", run["run_id"], typed=["r", "no", "q"])
    assert answer(admin, run, 105).status_code == 200


def test_run_open_in_the_terminal_cannot_be_changed_from_the_api(shop, llm, admin, monkeypatch):
    seen = []

    def look_then_quit(prompt=""):
        run = admin.get("/agent/runs").json()["runs"][0]
        detail = admin.get(f"/agent/runs/{run['run_id']}").json()
        assert detail["open_in_terminal"] is run["open_in_terminal"]
        seen.append((run["status"], run["open_in_terminal"], cancel(admin, run).status_code,
                     answer(admin, run, 106).status_code))
        return "q"

    monkeypatch.setattr("builtins.input", look_then_quit)
    monkeypatch.setattr(sys, "argv", ["run_agent.py"])
    run_agent.main()
    assert seen == [("working", True, 409, 409)]
    [run] = admin.get("/agent/runs").json()["runs"]  # the terminal has quit
    assert (run["started_by"], run["status"], run["open_in_terminal"]) == ("terminal", "waiting", False)
    assert cancel(admin, run).status_code == 200


def test_cancelled_run_cannot_be_resumed_in_the_terminal(shop, llm, mail, admin, monkeypatch):
    run = start(admin)
    answer(admin, run, 106)
    cancel(admin, run)
    with pytest.raises(SystemExit, match="was cancelled"):
        terminal(monkeypatch, "--resume", run["run_id"])
    with pytest.raises(SystemExit, match="No saved run"):
        terminal(monkeypatch, "--resume", "nope")
    assert mail.sent == []


def test_old_terminal_run_can_still_be_resumed(shop, llm, admin, monkeypatch, run_file):
    """Saved before the terminal used agent_runs, so it has no row there."""
    with sqlite_checkpointer(run_file) as saver:
        build_graph(saver).invoke(runs.EMPTY_STATE, run_config("older"))
    terminal(monkeypatch, "--resume", "older", typed=["q"])
    assert [r["run_id"] for r in admin.get("/agent/runs").json()["runs"]] == ["older"]


def test_terminal_works_on_an_old_database(shop, llm, monkeypatch):
    with database.engine.begin() as connection:
        connection.execute(text("ALTER TABLE agent_emails DROP COLUMN decided_by"))
        connection.execute(text("DROP TABLE agent_runs"))
    terminal(monkeypatch, typed=["r", "no"] * 5)
    assert {r.decided_by for r in saved_emails().values()} == {"terminal"} and len(saved_emails()) == 5


def test_lock_works_between_processes_and_is_freed_when_one_dies(run_file):
    code = ("import sqlite3, sys, time; c = sqlite3.connect(sys.argv[1], isolation_level=None); "
            "c.execute('BEGIN EXCLUSIVE'); print('locked', flush=True); time.sleep(60)")
    other = subprocess.Popen([sys.executable, "-c", code, str(run_file.with_suffix(".lock"))],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "locked"
        assert runs._is_locked() and runs._try_lock() is None
    finally:
        other.kill()
        other.wait()
    lock = runs._try_lock()
    assert lock is not None
    lock.close()


def test_errors_also_say_if_dry_run_is_on(shop, llm, admin, viewer):
    run = start(admin)
    for response, code in ((begin(admin), 409), (admin.get("/agent/runs/nope"), 404),
                           (answer(admin, run, 106, "reject"), 422)):
        assert response.status_code == code and response.json()["dry_run"] is True
    assert "dry_run" not in viewer.get("/agent/runs").json()


def test_api_run_resumed_in_the_terminal_is_open_there(shop, llm, admin, monkeypatch):
    """Who started the run does not matter, only who holds it now."""
    run = start(admin)
    path = f"/agent/runs/{run['run_id']}"
    seen = []
    monkeypatch.setattr("builtins.input", lambda prompt="": seen.append(admin.get(path).json()) or "q")
    monkeypatch.setattr(sys, "argv", ["run_agent.py", "--resume", run["run_id"]])
    run_agent.main()
    assert [(r["started_by"], r["open_in_terminal"]) for r in seen] == [(ADMIN_ID, True)]
    assert run["open_in_terminal"] is False and admin.get(path).json()["open_in_terminal"] is False


def test_terminal_flag_is_cleared_when_the_terminal_crashes(shop, llm, admin, monkeypatch):
    def crash(prompt=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", crash)
    monkeypatch.setattr(sys, "argv", ["run_agent.py"])
    with pytest.raises(KeyboardInterrupt):
        run_agent.main()
    [run] = admin.get("/agent/runs").json()["runs"]
    assert (run["status"], run["open_in_terminal"]) == ("waiting", False)


@pytest.mark.parametrize("addresses, count", [
    ("", 0), (FIRST, 1), (f"{FIRST}, {SECOND}, {FIRST.upper()}", 2),  # a repeat counts once
])
def test_address_count_is_a_number_and_matches_what_is_sent(shop, llm, smtp, admin, monkeypatch, addresses, count):
    monkeypatch.setenv("TEST_EMAILS", addresses)
    response = begin(admin)
    run = wait(admin, response.json()["run_id"])
    assert response.json()["test_address_count"] == run["test_address_count"] == count
    for number in (106, 105, 104, 103, 102):
        response = answer(admin, run, number)
    done = wait(admin, run["run_id"])
    assert (done["summary"]["dry_run"], done["summary"]["skipped"]) == (count, 5 - count) and smtp == []
    # The first approved customers get the addresses, the UI counts on this order
    assert [d["email_status"] for d in done["drafts"]] == ["dry_run"] * count + ["skipped"] * (5 - count)
    assert "@" not in response.text + admin.get("/agent/runs").text
