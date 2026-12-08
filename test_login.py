# TEST FILE ONLY
# Used to test login, logout, role redirects and page protection.
# Not required for the production application.
# Test case IDs (LA-01 ... LA-15) match the STS, Section 6.
# LA-16 (browser Back button) can only be tested by hand in a browser.
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from unittest.mock import patch

import app

ERROR_MESSAGE = b"Invalid email or password."

ACCOUNTS = {
    "Student": ("z.almousa@gmail.com", "Z1234", "/student"),
    "Staff": ("m.alotibi@gmail.com", "M1234", "/staff"),
    "Admin": ("s.alqahtani@gmail.com", "S1234", "/admin"),
}

PAGE_OF_ROLE = {"Student": "/student", "Staff": "/staff", "Admin": "/admin"}


@contextmanager
def temp_client():
    """Give a test client that works on a temporary copy of the database."""
    with tempfile.TemporaryDirectory() as folder:
        test_db = os.path.join(folder, "test_login.db")

        source = sqlite3.connect(app.DB_PATH)
        target = sqlite3.connect(test_db)
        source.backup(target)
        source.close()
        target.close()

        with patch.object(app, "DB_PATH", test_db):
            app.app.config["TESTING"] = True
            yield app.app.test_client()


def log_in(client, role):
    email, password, _ = ACCOUNTS[role]
    return client.post("/", data={"email": email, "password": password})


def session_of(client):
    with client.session_transaction() as current:
        return dict(current)


def test_valid_login_each_role():
    # LA-01, LA-02, LA-03
    with temp_client() as client:
        for role, (email, password, page) in ACCOUNTS.items():
            reply = client.post("/", data={"email": email, "password": password})
            assert reply.status_code == 302, f"{role}: no redirect"
            assert reply.headers["Location"] == page, f"{role}: wrong page"
            assert session_of(client)["role"] == role
            client.get("/logout")
            print(f"PASS: {role} login opens {page}")


def test_email_with_capitals_and_spaces():
    # LA-04
    with temp_client() as client:
        reply = client.post(
            "/", data={"email": "  Z.ALMOUSA@gmail.com ", "password": "Z1234"}
        )
        assert reply.status_code == 302
        assert reply.headers["Location"] == "/student"
        print("PASS: email with capitals and spaces is accepted.")


def test_invalid_credentials_are_rejected():
    # LA-05 wrong password, LA-06 unknown email, LA-07 password letter case,
    # LA-08 empty password, LA-09 SQL injection text
    bad_inputs = {
        "LA-05 wrong password": ("z.almousa@gmail.com", "bad"),
        "LA-06 unknown email": ("x@x.com", "a"),
        "LA-07 password letter case": ("z.almousa@gmail.com", "z1234"),
        "LA-08 empty password": ("z.almousa@gmail.com", ""),
        "LA-09 SQL injection text": ("' OR 1=1 --", "x"),
    }
    with temp_client() as client:
        for name, (email, password) in bad_inputs.items():
            reply = client.post("/", data={"email": email, "password": password})
            assert reply.status_code == 200, f"{name}: not the login page"
            assert ERROR_MESSAGE in reply.data, f"{name}: no error message"
            assert session_of(client) == {}, f"{name}: a session was created"
            print(f"PASS: {name} rejected.")


def test_logout_clears_session():
    # LA-10, LA-11
    with temp_client() as client:
        log_in(client, "Admin")
        assert session_of(client)["role"] == "Admin"

        reply = client.get("/logout")
        assert reply.status_code == 302
        assert reply.headers["Location"] == "/"
        assert session_of(client) == {}
        print("PASS: logout clears the session.")

        reply = client.get("/admin")
        assert reply.status_code == 302
        assert reply.headers["Location"] == "/"
        print("PASS: /admin is closed after logout.")


def test_protected_pages_need_login():
    # LA-12
    with temp_client() as client:
        for page in ["/student", "/staff", "/admin", "/borrow/1"]:
            reply = client.get(page)
            assert reply.status_code == 302, f"{page}: opened without login"
            assert reply.headers["Location"] == "/", f"{page}: wrong redirect"
            print(f"PASS: {page} needs login.")


def test_role_isolation():
    # LA-13: each role is sent to the login page for the other roles' pages
    with temp_client() as client:
        for role in ACCOUNTS:
            log_in(client, role)
            for other_role, page in PAGE_OF_ROLE.items():
                if other_role == role:
                    continue
                reply = client.get(page)
                assert reply.status_code == 302, f"{role} opened {page}"
                assert reply.headers["Location"] == "/", f"{role} on {page}"
                print(f"PASS: {role} cannot open {page}.")
            client.get("/logout")


def test_switching_accounts():
    # LA-14: the second login replaces the first session
    with temp_client() as client:
        log_in(client, "Student")
        assert session_of(client)["role"] == "Student"

        log_in(client, "Admin")
        assert session_of(client)["role"] == "Admin"
        assert client.get("/admin").status_code == 200
        assert client.get("/student").headers["Location"] == "/"
        print("PASS: Admin session replaced the Student session.")


def test_role_change_changes_login_page():
    # LA-15: sign up, log in, change the role as Admin, log in again
    with temp_client() as client:
        reply = client.post(
            "/signup",
            data={
                "name": "Test Student",
                "email": "test.student@example.com",
                "password": "Test123",
                "confirm": "Test123",
            },
        )
        assert reply.headers["Location"] == "/student"
        new_id = session_of(client)["user_id"]
        client.get("/logout")

        reply = client.post(
            "/", data={"email": "test.student@example.com", "password": "Test123"}
        )
        assert reply.headers["Location"] == "/student"
        client.get("/logout")

        log_in(client, "Admin")
        client.post(f"/admin/users/{new_id}/role", data={"role": "Staff"})
        client.get("/logout")

        reply = client.post(
            "/", data={"email": "test.student@example.com", "password": "Test123"}
        )
        assert reply.headers["Location"] == "/staff"
        print("PASS: after the role change the user lands on /staff.")