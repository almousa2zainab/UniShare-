import os
import re
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, abort
from markupsafe import escape
from datetime import datetime, timedelta
from borrowing import borrow_equipment, return_equipment
from rfid_reader import read_rfid

app = Flask(__name__)
app.secret_key = "change-this-to-any-random-text"

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unishare.db")

ROLE_HOME = {
    "Student": "student_home",
    "Staff": "staff_home",
    "Admin": "admin_home",
}


def get_user_by_email(email):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    user = conn.execute(
        "SELECT UserID, FullName, Email, Password, Role FROM User WHERE Email = ?",
        (email,),
    ).fetchone()
    conn.close()
    return user


def start_session(user_id, name, role):
    session.clear()
    session["user_id"] = user_id
    session["name"] = name
    session["role"] = role


@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        user = get_user_by_email(email)
        if user and user["Password"] == password:
            start_session(user["UserID"], user["FullName"], user["Role"])
            return redirect(url_for(ROLE_HOME[user["Role"]]))

        error = "Invalid email or password."

    return render_template("login.html", error=error, mode="login")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return render_template("login.html", mode="signup")

    name = request.form["name"].strip()
    email = request.form["email"].strip().lower()
    password = request.form["password"]
    confirm = request.form["confirm"]

    error = None
    if len(name) < 3:
        error = "Please enter your full name."
    elif len(password) < 6:
        error = "Password must be at least 6 characters."
    elif password != confirm:
        error = "Passwords do not match."

    if not error:
        conn = sqlite3.connect(DB_PATH)
        try:
            # New accounts are always Students. Roles are changed by the Administrator.
            cur = conn.execute(
                "INSERT INTO User (FullName, Email, Password, Role) VALUES (?, ?, ?, ?)",
                (name, email, password, "Student"),
            )
            conn.commit()
            start_session(cur.lastrowid, name, "Student")
            return redirect(url_for("student_home"))
        except sqlite3.IntegrityError:
            error = "This email is already registered."
        finally:
            conn.close()

    return render_template("login.html", error=error, mode="signup")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# Temporary placeholder pages (teammates will replace these)
def role_page(role, title):
    if session.get("role") != role:
        return redirect(url_for("login"))
    return (
        f"<h1>{title}</h1>"
        f"<p>Welcome, {escape(session['name'])}</p>"
        f"<a href='{url_for('logout')}'>Logout</a>"
    )

# ============ STUDENT PAGES (Refah) - replace the old student_home with this block ============
# Category name -> resource type (must match database.py exactly).
# Any other category (Microcontrollers, Sensors, Motors, ...) counts as equipment.
CATEGORY_TYPE = {
    "Candidate printed research papers": ("paper", "Research paper"),
    "Printed AI / CS graduation reports": ("report", "Graduation report"),
}


@app.route("/student")
def student_home():
    if session.get("role") != "Student":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT EquipmentID, EquipmentName, Category, Description, "
        "AcademicYear, Status FROM Equipment ORDER BY EquipmentID"
    ).fetchall()
    conn.close()

    items = []
    for row in rows:
        item = dict(row)
        item["type"], item["type_label"] = CATEGORY_TYPE.get(
            item["Category"], ("equipment", "Lab equipment")
        )
        items.append(item)

    counts = {
        "total": len(items),
        "available": sum(1 for i in items if i["Status"] == "Available"),
        "borrowed": sum(1 for i in items if i["Status"] == "Borrowed"),
        "equipment": sum(1 for i in items if i["type"] == "equipment"),
        "paper": sum(1 for i in items if i["type"] == "paper"),
        "report": sum(1 for i in items if i["type"] == "report"),
    }
    categories = sorted({i["Category"] for i in items})
    # Required tools for GP002 only
    required_tools = [
        "Arduino",
        "IMU Sensor",
        "Breadboard",
        "Jumper Wires"
    ]

    project_needs = []

    for tool_name in required_tools:
        matching_tool = next(
            (
                item for item in items
                if tool_name.lower() in item["EquipmentName"].strip().lower()
            ),
            None
        )

        project_needs.append({
            "name": tool_name,
            "equipment_id": matching_tool["EquipmentID"] if matching_tool else None,
            "status": matching_tool["Status"] if matching_tool else "Not Available"
        })
    # Get borrowing records for the logged-in student
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    borrowings = conn.execute(
        """
        SELECT
            br.RecordID,
            e.EquipmentName,
            br.BorrowDate,
            br.ExpectedReturnDate,
            br.ActualReturnDate,
            br.BorrowStatus
        FROM BorrowingRecord AS br
        JOIN Equipment AS e
            ON br.EquipmentID = e.EquipmentID
        WHERE br.UserID = ?
        ORDER BY br.RecordID DESC
        """,
        (session["user_id"],)
    ).fetchall()

    conn.close()



    return render_template(
        "student.html",
        name=session["name"],
        items=items,
        counts=counts,
        categories=categories,
        project_needs=project_needs,
        borrowings=borrowings,
    )

# ============ END STUDENT PAGES ============



# ========== STAFF RESOURCE MANAGEMENT(Shoug) ==========

PAPER_CAT = "Candidate printed research papers"
REPORT_CAT = "Printed AI / CS graduation reports"

STAFF_CATEGORIES = [
    "Microcontrollers",
    "Prototyping",
    "Sensors",
    "Motors",
    PAPER_CAT,
    REPORT_CAT,
]

ALL_STATUSES = ("Available", "Borrowed", "Maintenance")


def clean_resource_form(form):
    return {
        "name": form.get("name", "").strip(),
        "category": form.get("category", ""),
        "description": form.get("description", "").strip(),
        "academic_year": form.get("academic_year", "").strip(),
        "rfid": form.get("rfid", "").strip().upper(),
        "status": form.get("status", "Available"),
    }


def validate_resource(data):
    if not data["name"]:
        return "Resource name is required."
    if data["category"] not in STAFF_CATEGORIES:
        return "Please choose a valid category."
    if data["academic_year"] and not re.fullmatch(r"\d{4}", data["academic_year"]):
        return "Academic year must be 4 digits, for example 2026."
    return None


def friendly_db_error(e):
    if "EquipmentRFID" in str(e):
        return "This RFID UID is already assigned to another resource."
    return str(e)


@app.route("/staff")
def staff_home():

    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)


    resource_types = conn.execute(
       "SELECT COUNT(DISTINCT Category) FROM Equipment"
    ).fetchone()[0]


    available_resources = conn.execute(
        "SELECT COUNT(*) FROM Equipment WHERE Status = 'Available'"
    ).fetchone()[0]


    borrowed_resources = conn.execute(
        "SELECT COUNT(*) FROM BorrowingRecord WHERE BorrowStatus = 'Borrowed'"
    ).fetchone()[0]


    printed_reports = conn.execute(
        "SELECT COUNT(*) FROM Equipment WHERE Category IN (?, ?)",
        (PAPER_CAT, REPORT_CAT)
    ).fetchone()[0]

    recent_resources = conn.execute(
        """SELECT EquipmentName, Category, Status
           FROM Equipment
           ORDER BY EquipmentID DESC
           LIMIT 5"""
    ).fetchall()

    conn.close()

    return render_template(
        "staff/dashboard.html",
        staff_name=session["name"],
        resource_types=resource_types,
        available_resources=available_resources,
        borrowed_resources=borrowed_resources,
        printed_reports=printed_reports,
        recent_resources=recent_resources
    )

# ========== STAFF BORROWING RECORDS (Student 5) ==========
# Displays borrowing records for Staff.
# TODO: Student 3 - Connect the Return button workflow.
# TODO: Student 7 - Integrate trusted RFID verification.

@app.route("/staff/borrowing-records")
def staff_borrowing_records():
    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    transactions = conn.execute("""
        SELECT
            b.RecordID,
            e.EquipmentName,
            b.BorrowDate,
            b.ExpectedReturnDate,
            b.BorrowStatus,
            e.Category
        FROM BorrowingRecord b
        JOIN Equipment e
            ON b.EquipmentID = e.EquipmentID
        ORDER BY b.RecordID DESC
    """).fetchall()

    conn.close()

    return render_template(
        "staff/borrowing_records.html",
        transactions=transactions,
        staff_name=session["name"]
    )


# VIEW ALL RESOURCES (search + filters)

@app.route("/staff/resources")
def staff_resources():

    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    category = request.args.get("category", "")

    sql = "SELECT * FROM Equipment WHERE 1=1"
    params = []

    if q:
        like = f"%{q}%"
        sql += """ AND (EquipmentName LIKE ?
                    OR Description LIKE ?
                    OR EquipmentRFID LIKE ?)"""
        params += [like, like, like]

    if status in ALL_STATUSES:
        sql += " AND Status = ?"
        params.append(status)

    if category in STAFF_CATEGORIES:
        sql += " AND Category = ?"
        params.append(category)

    sql += " ORDER BY EquipmentID"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    resources = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template(
        "staff/resources.html",
        resources=resources,
        staff_name=session["name"],
        q=q,
        status=status,
        category=category,
        statuses=ALL_STATUSES,
        categories=STAFF_CATEGORIES
    )


# ADD RESOURCE

@app.route("/staff/resources/add", methods=["GET", "POST"])
def staff_add_resource():

    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    error = None
    form = {}

    if request.method == "POST":
        form = clean_resource_form(request.form)
        error = validate_resource(form)

        if not error:
            conn = sqlite3.connect(DB_PATH)
            try:
                conn.execute(
                    """INSERT INTO Equipment
                       (EquipmentName, Category, Description,
                        AcademicYear, EquipmentRFID, Status, UploadedBy)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        form["name"],
                        form["category"],
                        form["description"],
                        form["academic_year"] or None,
                        form["rfid"] or None,
                        "Available",
                        session["user_id"]
                    )
                )
                conn.commit()
                return redirect(url_for("staff_resources"))

            except sqlite3.IntegrityError as e:
                error = friendly_db_error(e)

            finally:
                conn.close()

    return render_template(
        "staff/add_resource.html",
        staff_name=session["name"],
        categories=STAFF_CATEGORIES,
        form=form,
        error=error
    )


# EDIT RESOURCE

@app.route("/staff/resources/edit/<int:equipment_id>",
           methods=["GET", "POST"])
def staff_edit_resource(equipment_id):

    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        resource = conn.execute(
            "SELECT * FROM Equipment WHERE EquipmentID = ?",
            (equipment_id,)
        ).fetchone()

        if resource is None:
            abort(404)

        error = None

        if request.method == "POST":
            data = clean_resource_form(request.form)
            error = validate_resource(data)

            if not error and data["status"] not in ALL_STATUSES:
                error = "Invalid status."

            # Student 3 - Protect borrowing and return statuses.
            # Borrowed and Available are managed by the borrowing/return workflow.
            # TODO: Student 7 - Connect trusted RFID verification.

            if not error and data["status"] != resource["Status"]:
              if (data["status"] == "Borrowed" or resource["Status"] == "Borrowed"):
                 error = (
                    "Borrowing and returning must use the "
                    "RFID-verified workflow.")

            if not error:
                try:
                    conn.execute(
                        """UPDATE Equipment
                           SET EquipmentName = ?,
                               Category = ?,
                               Description = ?,
                               AcademicYear = ?,
                               EquipmentRFID = ?,
                               Status = ?
                           WHERE EquipmentID = ?""",
                        (
                            data["name"],
                            data["category"],
                            data["description"],
                            data["academic_year"] or None,
                            data["rfid"] or None,
                            data["status"],
                            equipment_id
                        )
                    )
                    conn.commit()
                    return redirect(url_for("staff_resources"))

                except sqlite3.IntegrityError as e:
                    error = friendly_db_error(e)

            # keep what the user typed so the form is not reset
            resource = {
                "EquipmentID": equipment_id,
                "EquipmentName": data["name"],
                "Category": data["category"],
                "Description": data["description"],
                "AcademicYear": data["academic_year"],
                "EquipmentRFID": data["rfid"],
                "Status": data["status"],
            }

        return render_template(
            "staff/edit_resource.html",
            resource=resource,
            staff_name=session["name"],
            categories=STAFF_CATEGORIES,
            error=error
        )

    finally:
        conn.close()


# PRINTED PROJECT REPORTS (search + filters)

@app.route("/staff/reports")
def staff_reports():

    if session.get("role") != "Staff":
        return redirect(url_for("login"))

    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    category = request.args.get("category", "")

    report_categories = [PAPER_CAT, REPORT_CAT]

    sql = "SELECT * FROM Equipment WHERE Category IN (?, ?)"
    params = [PAPER_CAT, REPORT_CAT]

    if q:
        like = f"%{q}%"
        sql += """ AND (EquipmentName LIKE ?
                    OR Description LIKE ?
                    OR EquipmentRFID LIKE ?
                    OR AcademicYear LIKE ?)"""
        params += [like, like, like, like]

    if status in ALL_STATUSES:
        sql += " AND Status = ?"
        params.append(status)

    if category in report_categories:
        sql += " AND Category = ?"
        params.append(category)

    sql += " ORDER BY EquipmentID"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    reports = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template(
        "staff/printed_reports.html",
        reports=reports,
        staff_name=session["name"],
        q=q,
        status=status,
        category=category,
        statuses=ALL_STATUSES,
        categories=report_categories
    )

# ========== END STAFF RESOURCE MANAGEMENT(Shoug) ==========

# ========== ADMIN PAGES (Lara) ==========
@app.route("/admin")
def admin_home():
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)

    # Number of available resources
    available_resources = conn.execute(
        "SELECT COUNT(*) FROM Equipment WHERE Status = 'Available'"
    ).fetchone()[0]

    # Number of currently borrowed resources
    currently_borrowed = conn.execute(
        "SELECT COUNT(*) FROM BorrowingRecord WHERE BorrowStatus = 'Borrowed'"
    ).fetchone()[0]

    # Number of printed graduation reports
    printed_reports = conn.execute(
        """SELECT COUNT(*) FROM Equipment
           WHERE Category = 'Printed AI / CS graduation reports'"""
    ).fetchone()[0]

    # Number of different resource categories
    resource_types = conn.execute(
        "SELECT COUNT(DISTINCT Category) FROM Equipment"
    ).fetchone()[0]
    # Get 3 resources for the dashboard snapshot
    resources = conn.execute(
    """SELECT EquipmentName, Category, Status
       FROM Equipment
       ORDER BY EquipmentID
       LIMIT 3"""
    ).fetchall()
    recent_activity = conn.execute(
    """
    SELECT User.FullName,
           Equipment.EquipmentName,
           BorrowingRecord.RequestDate,
           BorrowingRecord.BorrowStatus
    FROM BorrowingRecord
    JOIN User
        ON BorrowingRecord.UserID = User.UserID
    JOIN Equipment
        ON BorrowingRecord.EquipmentID = Equipment.EquipmentID
    ORDER BY BorrowingRecord.RequestDate DESC
    LIMIT 3
    """
).fetchall()
    conn.close()

    return render_template(
        "admin/dashboard.html",
        available_resources=available_resources,
        currently_borrowed=currently_borrowed,
        printed_reports=printed_reports,
        resource_types=resource_types,
        resources=resources,
        recent_activity=recent_activity,
        admin_name=session["name"]
    )
@app.route("/admin/resources")
def admin_resources():
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    resources = conn.execute(
        """SELECT EquipmentID, EquipmentName, Category, Description,
                  AcademicYear, EquipmentRFID, Status, UploadedBy
           FROM Equipment
           ORDER BY EquipmentID"""
    ).fetchall()

    conn.close()

    return render_template(
        "admin/resources.html",
        resources=resources,
        admin_name=session["name"]
    )
@app.route("/admin/resources/add", methods=["GET", "POST"])
def add_resource():
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    error = None

    if request.method == "POST":
        name = request.form["name"].strip()
        category = request.form["category"].strip()
        description = request.form["description"].strip()
        academic_year = request.form["academic_year"].strip()
        rfid = request.form["rfid"].strip()

        if not name:
            error = "Resource name is required."

        else:
            conn = sqlite3.connect(DB_PATH)

            try:
                conn.execute(
                    """INSERT INTO Equipment
                       (EquipmentName, Category, Description,
                        AcademicYear, EquipmentRFID, Status, UploadedBy)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        name,
                        category,
                        description,
                        academic_year or None,
                        rfid or None,
                        "Available",
                        session["user_id"]
                    )
                )

                conn.commit()
                return redirect(url_for("admin_resources"))

            except sqlite3.IntegrityError as e:
                conn.rollback()
                error = friendly_db_error(e)

            finally:
                conn.close()

    return render_template(
        "admin/add_resource.html",
        admin_name=session["name"],
        error=error
    )
@app.route("/admin/resources/delete/<int:equipment_id>", methods=["POST"])
def delete_resource(equipment_id):
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)

    conn.execute(
        "DELETE FROM Equipment WHERE EquipmentID = ?",
        (equipment_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("admin_resources"))
@app.route("/admin/resources/edit/<int:equipment_id>", methods=["GET", "POST"])
def edit_resource(equipment_id):
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    if request.method == "POST":
        name = request.form["name"].strip()
        category = request.form["category"].strip()
        description = request.form["description"].strip()
        academic_year = request.form["academic_year"].strip()
        rfid = request.form["rfid"].strip()
        status = request.form["status"]
        # Student 3 - Prevent manual borrowing and returning.

        current_resource = conn.execute(
        "SELECT Status FROM Equipment WHERE EquipmentID = ?",
        (equipment_id,)).fetchone()

        if current_resource is None:
             conn.close()
             abort(404)

        current_status = current_resource["Status"]

        if status not in ALL_STATUSES:
            conn.close()
            abort(400, "Invalid resource status.")

        if status != current_status:
            if status == "Borrowed" or current_status == "Borrowed":
                conn.close()
                abort(403, "Borrowing and returning require RFID verification.")
        conn.execute(
            """UPDATE Equipment
               SET EquipmentName = ?,
                   Category = ?,
                   Description = ?,
                   AcademicYear = ?,
                   EquipmentRFID = ?,
                   Status = ?
               WHERE EquipmentID = ?""",
            (
                name,
                category,
                description,
                academic_year or None,
                rfid or None,
                status,
                equipment_id
            )
        )

        conn.commit()
        conn.close()

        return redirect(url_for("admin_resources"))

    resource = conn.execute(
        "SELECT * FROM Equipment WHERE EquipmentID = ?",
        (equipment_id,)
    ).fetchone()

    conn.close()

    return render_template(
        "admin/edit_resource.html",
        resource=resource,
        admin_name=session["name"]
    )
@app.route("/admin/transactions")
def admin_transactions():
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    transactions = conn.execute(
        """
        SELECT BorrowingRecord.RecordID,
               User.FullName,
               Equipment.EquipmentName,
               BorrowingRecord.RequestDate,
               BorrowingRecord.BorrowDate,
               BorrowingRecord.ExpectedReturnDate,
               BorrowingRecord.ActualReturnDate,
               BorrowingRecord.BorrowStatus
        FROM BorrowingRecord
        JOIN User
            ON BorrowingRecord.UserID = User.UserID
        JOIN Equipment
            ON BorrowingRecord.EquipmentID = Equipment.EquipmentID
        ORDER BY BorrowingRecord.RecordID DESC
        """
    ).fetchall()

    conn.close()

    return render_template(
        "admin/transactions.html",
        transactions=transactions,
        admin_name=session["name"]
    )

# SECURITY: Transaction status cannot be edited manually.
# Borrowing is completed through the student borrowing workflow.
# Returning requires trusted RFID verification.

@app.route("/admin/transactions/<int:record_id>/status", methods=["POST"])
def update_transaction_status(record_id):
    if session.get("role") != "Admin":
        abort(403)

    abort(403, "Manual transaction status changes are disabled.")

@app.route("/admin/users")
def admin_users():
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    users = conn.execute(
        """
        SELECT UserID, FullName, Email, Role
        FROM User
        ORDER BY UserID
        """
    ).fetchall()

    conn.close()

    return render_template(
        "admin/users.html",
        users=users,
        admin_name=session["name"]
    )

@app.route("/admin/users/<int:user_id>/role", methods=["POST"])
def update_user_role(user_id):
    if session.get("role") != "Admin":
        return redirect(url_for("login"))

    new_role = request.form["role"]

    if new_role not in ["Student", "Staff", "Admin"]:
        return redirect(url_for("admin_users"))

    conn = sqlite3.connect(DB_PATH)

    conn.execute(
        "UPDATE User SET Role = ? WHERE UserID = ?",
        (new_role, user_id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("admin_users"))

# ========== END ADMIN PAGES ==========


# ========== BORROW EQUIPMENT PAGE (Student 3) ==========

@app.route("/borrow/<int:equipment_id>")
def borrow_page(equipment_id):
    if session.get("role") != "Student":
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        equipment = conn.execute(
            """SELECT EquipmentID, EquipmentName, Category,
                      Description, Status
               FROM Equipment
               WHERE EquipmentID = ?""",
            (equipment_id,)
        ).fetchone()
    finally:
        conn.close()

    if equipment is None:
        return "Equipment not found.", 404

    if equipment["Status"] != "Available":
        return "Equipment is not available.", 409

    today = datetime.now().date()

    return render_template(
        "borrow_equipment.html",
        equipment=equipment,
        name=session.get("name"),
        min_date=(today + timedelta(days=1)).isoformat(),
        max_date=(today + timedelta(days=14)).isoformat(),
        borrowing_success=False
    )


@app.route("/borrow/start", methods=["POST"])
def start_borrow():
    # Only students can start borrowing
    if session.get("role") != "Student":
        return {"success": False, "message": "Unauthorized."}, 403

    data = request.get_json(silent=True) or {}

    equipment_id = data.get("equipment_id")
    expected_return_date = data.get("expected_return_date")

    # Validate equipment ID
    try:
        equipment_id = int(equipment_id)
        if equipment_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return {
            "success": False,
            "message": "Invalid equipment ID."
        }, 400

    # Validate return date
    try:
        selected_date = datetime.strptime(
            expected_return_date, "%Y-%m-%d"
        ).date()
    except (TypeError, ValueError):
        return {
            "success": False,
            "message": "Please select a valid return date."
        }, 400

    today = datetime.now().date()

    if not today + timedelta(days=1) <= selected_date <= today + timedelta(days=14):
        return {
            "success": False,
            "message": "Return date must be within 1 to 14 days."
        }, 400

    # Check equipment availability
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        equipment = conn.execute(
            """SELECT Status
               FROM Equipment
               WHERE EquipmentID = ?""",
            (equipment_id,)
        ).fetchone()
    finally:
        conn.close()

    if equipment is None:
        return {
            "success": False,
            "message": "Equipment not found."
        }, 404

    if equipment["Status"] != "Available":
        return {
            "success": False,
            "message": "Equipment is not available."
        }, 409

    # Clear any previous receipt before starting a new request.
    session.pop("completed_borrow", None)

    # Save pending borrowing details for RFID integration
    session["pending_borrow"] = {
        "equipment_id": equipment_id,
        "expected_return_date": selected_date.isoformat()
    }

    return {
        "success": True,
        "message": "Borrowing request is ready. Waiting for RFID scan."
    }


# BORROWING INTEGRATION - Student 3
#
# TODO: Student 7 - RFID Integration
# Call this function only after a trusted RFID scan.
# Do NOT accept RFID values directly from the browser.
# Ensure the scan belongs to the correct student request.

def complete_borrow_after_rfid(scanned_rfid):
    """Complete a pending borrowing after trusted RFID verification."""

    if session.get("role") != "Student":
        return False, "Unauthorized."

    user_id = session.get("user_id")
    if not user_id:
        return False, "User session not found."

    pending = session.get("pending_borrow")
    if not pending:
        return False, "No pending borrowing request."

    if not isinstance(scanned_rfid, str) or not scanned_rfid.strip():
        return False, "RFID scan is required."

    success, message = borrow_equipment(
        user_id,
        pending["equipment_id"],
        scanned_rfid,
        pending["expected_return_date"]
    )

    if success:
        session.pop("pending_borrow", None)

    return success, message


@app.route("/borrow/verify-rfid", methods=["POST"])
def verify_borrow_rfid():

    # Only students can verify borrowing requests.
    if session.get("role") != "Student":
        return {
            "success": False,
            "message": "Unauthorized."
        }, 403

    # Make sure there is a pending borrowing request.
    if not session.get("pending_borrow"):
        return {
            "success": False,
            "message": "No pending borrowing request."
        }, 400

    # Read the RFID directly from the trusted Arduino reader.
    scanned_rfid = read_rfid(timeout=30)

    if not scanned_rfid:
        return {
            "success": False,
            "message": "No RFID card detected. Please try again."
        }, 408

    # Complete borrowing using the existing verification function.
    # Keep borrowing details before the pending request is cleared.
    pending = session["pending_borrow"].copy()

    success, message = complete_borrow_after_rfid(scanned_rfid)

    if not success:
        return {
            "success": False,
            "message": message
        }, 400

    # Save successful borrowing details for the confirmation page.
    session["completed_borrow"] = {
        "user_id": session["user_id"],
        "equipment_id": pending["equipment_id"],
        "expected_return_date": pending["expected_return_date"]
    }

    return {
        "success": True,
        "message": message
    }, 200

# ========== BORROWING SUCCESS PAGE (Student 3) ==========

@app.route("/borrow/success")
def borrowing_success():

    if session.get("role") != "Student":
        return redirect(url_for("login"))

    completed = session.get("completed_borrow")

    if not completed:
        return redirect(url_for("student_home"))

    if completed["user_id"] != session.get("user_id"):
        return redirect(url_for("student_home"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        resource = conn.execute(
            """
            SELECT
                e.EquipmentID,
                e.EquipmentName,
                e.Category,
                br.ExpectedReturnDate
            FROM BorrowingRecord br
            JOIN Equipment e
                ON br.EquipmentID = e.EquipmentID
            WHERE br.UserID = ?
              AND br.EquipmentID = ?
              AND br.ExpectedReturnDate = ?
              AND br.BorrowStatus = 'Borrowed'
            ORDER BY br.RecordID DESC
            LIMIT 1
            """,
            (
                session["user_id"],
                completed["equipment_id"],
                completed["expected_return_date"]
            )
        ).fetchone()

    finally:
        conn.close()

    if resource is None:
        return redirect(url_for("student_home"))

    if resource["Category"] == PAPER_CAT:
        resource_type = "Research Paper"

    elif resource["Category"] == REPORT_CAT:
        resource_type = "Project"

    else:
        resource_type = "Equipment"

    session.pop("completed_borrow", None)

    return render_template(
        "borrow_equipment.html",
        name=session["name"],
        equipment=resource,
        resource_type=resource_type,
        borrowing_success=True
    )


# RETURN INTEGRATION - Student 3
#
# TODO: Student 3
# Connect the Return buttons from Staff Borrowings
# and Admin Transactions to the RFID verification flow.
# Add a protected Flask route for starting the return.
#
# TODO: Student 7
# Integrate the physical RFID reader and securely
# deliver the scan result to this function.
#
# NOTE:
# Students 5 and 6 only provide the UI and Return buttons.
# They do NOT implement the return functionality.

def complete_return_after_rfid(record_id, scanned_rfid):
    """
    Complete an equipment return after trusted RFID verification.
    """

    if session.get("role") not in ("Staff", "Admin"):
        return False, "Unauthorized."

    user_id = session.get("user_id")

    if not user_id:
        return False, "User session not found."

    if not isinstance(scanned_rfid, str) or not scanned_rfid.strip():
        return False, "RFID scan is required."

    success, message = return_equipment(
        user_id,
        record_id,
        scanned_rfid
    )

    return success, message


@app.route("/return/verify-rfid/<int:record_id>", methods=["POST"])
def verify_return_rfid(record_id):

    # Only Staff and Admin can confirm returns.
    if session.get("role") not in ("Staff", "Admin"):
        return {
            "success": False,
            "message": "Unauthorized."
        }, 403

    # Read the RFID directly from the trusted Arduino reader.
    scanned_rfid = read_rfid(timeout=30)

    if not scanned_rfid:
        return {
            "success": False,
            "message": "No RFID card detected. Please try again."
        }, 408

    # Complete return using the existing verification function.
    success, message = complete_return_after_rfid(
        record_id,
        scanned_rfid
    )

    if not success:
        return {
            "success": False,
            "message": message
        }, 400

    return {
        "success": True,
        "message": message
    }, 200


@app.route("/resources/scan-rfid", methods=["POST"])
def scan_resource_rfid():

    if session.get("role") not in ("Staff", "Admin"):
        return {
            "success": False,
            "message": "Unauthorized."
        }, 403

    scanned_rfid = read_rfid(timeout=30)

    if not scanned_rfid:
        return {
            "success": False,
            "message": "No RFID card detected. Please try again."
        }, 408

    return {
        "success": True,
        "rfid": scanned_rfid,
        "message": "RFID scanned successfully."
    }, 200

@app.route("/return/<int:record_id>", methods=["GET"])
def return_verification(record_id):

    if session.get("role") not in ("Staff", "Admin"):
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        record = conn.execute(
            """
            SELECT
                br.RecordID,
                br.BorrowStatus,
                e.EquipmentName,
                e.Category,
                br.BorrowDate,
                br.ExpectedReturnDate

            FROM BorrowingRecord br
            JOIN Equipment e
                ON br.EquipmentID = e.EquipmentID
            WHERE br.RecordID = ?
            """,
            (record_id,)
        ).fetchone()
    finally:
        conn.close()

    if record is None:
        abort(404)

    if record["BorrowStatus"] != "Borrowed":
        abort(409, "This equipment is not currently borrowed.")

    return render_template(
        "return_verification.html",
        record=record
    )

if __name__ == "__main__":
    app.run(debug=True)
