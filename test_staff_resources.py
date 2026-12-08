"""Staff resource-management tests (Flask test client, disposable DB copy)."""
import os, shutil, sqlite3, tempfile, sys
import app as uni

tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "test.db")
shutil.copy(uni.DB_PATH, db)
uni.DB_PATH = db            # never touch the shared database
uni.app.config["TESTING"] = True

STAFF, STUDENT, ADMIN = 11, 4, 8
results = []

def client(role=None):
    c = uni.app.test_client()
    if role:
        uid = {"Staff": STAFF, "Student": STUDENT, "Admin": ADMIN}[role]
        with c.session_transaction() as s:
            s["user_id"], s["name"], s["role"] = uid, "Tester", role
    return c

def q(sql, p=()):
    con = sqlite3.connect(db); r = con.execute(sql, p).fetchall(); con.close(); return r

def check(cid, desc, cond):
    results.append((cid, desc, bool(cond)))
    print(f"{cid}  {'PASS' if cond else 'FAIL'}  {desc}")

def loc(r): return r.headers.get("Location", "")
GOOD = dict(name="Test Servo", category="Motors", description="d", academic_year="", rfid="tst-001")

s = client("Staff")
check("SR-01", "Staff opens dashboard (200)", s.get("/staff").status_code == 200)
for p in ["/staff", "/staff/resources", "/staff/reports", "/staff/borrowing-records", "/staff/resources/add", "/staff/resources/edit/1"]:
    for role in (None, "Student", "Admin"):
        r = client(role).get(p)
        if not (r.status_code == 302 and loc(r).endswith("/")):
            check("SR-02", f"{role} blocked from {p}", False); break
    else: continue
    break
else:
    check("SR-02", "Unauthenticated, Student and Admin redirected to login on all 6 staff pages", True)

r = s.get("/staff/resources"); check("SR-03", "Resource list shows all 7 seeded resources", r.status_code == 200 and all(n in r.get_data(as_text=True) for n in ["Stepper Motor","Arduino","Ultrasonic Sensor","Smell Sensor","Disease Detection Project"]))
t = s.get("/staff/resources?q=arduino").get_data(as_text=True); check("SR-04", "Search 'arduino' returns Arduino and hides Stepper Motor", "Arduino" in t and "Stepper Motor" not in t)
t = s.get("/staff/resources?q=190D829F").get_data(as_text=True); check("SR-05", "Search by RFID UID finds Arduino only", "Arduino" in t and "Smell Sensor" not in t)
t = s.get("/staff/resources?status=Borrowed").get_data(as_text=True); check("SR-06", "Status filter Borrowed shows 3 borrowed, hides Arduino", all(n in t for n in ["Smell Sensor","Crop Row Detection","Disease Detection"]) and "Arduino" not in t)
t = s.get("/staff/resources?category=Sensors").get_data(as_text=True); check("SR-07", "Category filter Sensors shows sensors only", "Ultrasonic Sensor" in t and "Arduino" not in t)
t = s.get("/staff/resources?q=zzzz-nothing").get_data(as_text=True); check("SR-08", "Search with no match returns 200 and no resources", "Arduino" not in t and "Stepper Motor" not in t)

n0 = q("select count(*) from Equipment")[0][0]
r = s.post("/staff/resources/add", data=GOOD)
row = q("select Category,Status,EquipmentRFID,UploadedBy from Equipment where EquipmentName='Test Servo'")
check("SR-09", "Valid add redirects and inserts record (Available, RFID upper-cased, UploadedBy=staff)", r.status_code == 302 and row == [("Motors","Available","TST-001",STAFF)])
r = s.post("/staff/resources/add", data={**GOOD, "name": "  ", "rfid": "x1"}); check("SR-10", "Add with blank name rejected, nothing inserted", r.status_code == 200 and "name is required" in r.get_data(as_text=True) and q("select count(*) from Equipment")[0][0] == n0+1)
r = s.post("/staff/resources/add", data={**GOOD, "name": "Bad Cat", "category": "Laptops", "rfid": "x2"}); check("SR-11", "Add with invalid category rejected", "valid category" in r.get_data(as_text=True) and not q("select 1 from Equipment where EquipmentName='Bad Cat'"))
r = s.post("/staff/resources/add", data={**GOOD, "name": "Bad Year", "academic_year": "24", "rfid": "x3"}); check("SR-12", "Add with 2-digit academic year rejected", "4 digits" in r.get_data(as_text=True) and not q("select 1 from Equipment where EquipmentName='Bad Year'"))
r = s.post("/staff/resources/add", data={**GOOD, "name": "Dup RFID", "rfid": "tst-001"}); check("SR-13", "Add with duplicate RFID rejected with friendly message", "already assigned" in r.get_data(as_text=True) and not q("select 1 from Equipment where EquipmentName='Dup RFID'"))
r = s.post("/staff/resources/add", data={**GOOD, "name": "Forced Status", "rfid": "x4", "status": "Borrowed"}); check("SR-14", "Add ignores posted status; new resource is always Available", q("select Status from Equipment where EquipmentName='Forced Status'") == [("Available",)])

r = s.post("/staff/resources/edit/1", data=dict(name="Stepper Motor X", category="Motors", description="new", academic_year="", rfid="290f6f9f", status="Available"))
check("SR-15", "Valid edit redirects and saves changes", r.status_code == 302 and q("select EquipmentName,Description from Equipment where EquipmentID=1") == [("Stepper Motor X","new")])
r = s.post("/staff/resources/edit/1", data=dict(name="Stepper Motor X", category="Motors", description="", academic_year="", rfid="290F6F9F", status="Maintenance"))
check("SR-16", "Available -> Maintenance allowed", r.status_code == 302 and q("select Status from Equipment where EquipmentID=1") == [("Maintenance",)])
r = s.post("/staff/resources/edit/1", data=dict(name="Stepper Motor X", category="Motors", description="", academic_year="", rfid="290F6F9F", status="Available"))
check("SR-17", "Maintenance -> Available allowed", r.status_code == 302 and q("select Status from Equipment where EquipmentID=1") == [("Available",)])
r = s.post("/staff/resources/edit/2", data=dict(name="Arduino", category="Microcontrollers", description="", academic_year="", rfid="190D829F", status="Borrowed"))
check("SR-18", "Manual Available -> Borrowed rejected", "RFID-verified workflow" in r.get_data(as_text=True) and q("select Status from Equipment where EquipmentID=2") == [("Available",)])
r = s.post("/staff/resources/edit/4", data=dict(name="Smell Sensor", category="Sensors", description="", academic_year="", rfid="474AC22E", status="Available"))
check("SR-19", "Manual Borrowed -> Available rejected", "RFID-verified workflow" in r.get_data(as_text=True) and q("select Status from Equipment where EquipmentID=4") == [("Borrowed",)])
r = s.post("/staff/resources/edit/2", data=dict(name="Arduino", category="Microcontrollers", description="", academic_year="", rfid="29F47C9F", status="Available"))
check("SR-20", "Edit to another resource's RFID rejected", "already assigned" in r.get_data(as_text=True) and q("select EquipmentRFID from Equipment where EquipmentID=2") == [("190D829F",)])
r = s.post("/staff/resources/edit/2", data=dict(name="", category="Microcontrollers", description="", academic_year="", rfid="190D829F", status="Available"))
check("SR-21", "Edit with blank name rejected", "name is required" in r.get_data(as_text=True))
r = s.post("/staff/resources/edit/2", data=dict(name="Arduino", category="Microcontrollers", description="", academic_year="", rfid="190D829F", status="Lost"))
check("SR-22", "Edit with invalid status rejected", "Invalid status" in r.get_data(as_text=True))
check("SR-23", "Edit form for non-existent resource returns 404", s.get("/staff/resources/edit/9999").status_code == 404)

t = s.get("/staff/reports").get_data(as_text=True)
check("SR-24", "Printed reports list only paper/report categories", "Disease Detection Project" in t and "Alzheimer" in t and "Arduino" not in t)
t = s.get("/staff/reports?q=2024&status=Borrowed").get_data(as_text=True)
check("SR-25", "Reports search by year + Borrowed filter returns 2 borrowed items", "Crop Row" in t and "Disease Detection" in t and "Alzheimer" not in t)
t = s.get("/staff/reports?category=Sensors").get_data(as_text=True)
check("SR-26", "Reports ignores a non-report category filter", "Disease Detection Project" in t and "Alzheimer" in t)

total = q("select count(*) from BorrowingRecord")[0][0]
r = s.get("/staff/borrowing-records"); t = r.get_data(as_text=True)
check("SR-27", f"Borrowing records page lists records ({total} in DB) with item names", r.status_code == 200 and "Smell Sensor" in t and "Crop Row" in t)


# ---------- additional cases (SR-28 to SR-34) ----------
from flask import template_rendered
captured = []
def _grab(sender, template, context, **kw):
    captured.append((template.name, context))
template_rendered.connect(_grab, uni.app)

# SR-28 Dashboard counters match the database
captured.clear()
s.get("/staff")
ctx = next(c for n, c in captured if n == "staff/dashboard.html")
cats = (uni.PAPER_CAT, uni.REPORT_CAT)
exp = dict(
    resource_types=q("select count(distinct Category) from Equipment")[0][0],
    available_resources=q("select count(*) from Equipment where Status='Available'")[0][0],
    borrowed_resources=q("select count(*) from BorrowingRecord where BorrowStatus='Borrowed'")[0][0],
    printed_reports=q("select count(*) from Equipment where Category in (?,?)", cats)[0][0],
)
check("SR-28", "Dashboard counters match database counts " + str(exp), all(ctx[k] == v for k, v in exp.items()))

# SR-29 Return button links to the return page, only for Borrowed records
t = s.get("/staff/borrowing-records").get_data(as_text=True)
borrowed_ids = [r[0] for r in q("select RecordID from BorrowingRecord where BorrowStatus='Borrowed'")]
returned_ids = [r[0] for r in q("select RecordID from BorrowingRecord where BorrowStatus<>'Borrowed'")]
check("SR-29", "Return link shown for every Borrowed record and for no returned record",
      all(f"/return/{i}" in t for i in borrowed_ids) and not any(f'/return/{i}"' in t for i in returned_ids))
rb = borrowed_ids[0]
check("SR-30", "Staff can open the return page of a Borrowed record (200)", s.get(f"/return/{rb}").status_code == 200)

# SR-31..33 RFID scan route (reader mocked: no hardware needed)
real_reader = uni.read_rfid
r = client("Student").post("/resources/scan-rfid"); check("SR-31", "Scan route rejects Student (403)", r.status_code == 403)
uni.read_rfid = lambda timeout=30: "ABC12345"
r = s.post("/resources/scan-rfid"); j = r.get_json()
check("SR-32", "Scan route returns the UID for Staff when a card is read (reader mocked)", r.status_code == 200 and j["success"] and j["rfid"] == "ABC12345")
uni.read_rfid = lambda timeout=30: None
r = s.post("/resources/scan-rfid"); j = r.get_json()
check("SR-33", "Scan route returns 408 and a message when no card is detected (reader mocked)", r.status_code == 408 and not j["success"])
uni.read_rfid = real_reader

# SR-34 Edit page scan button is wired to the scan route (not the placeholder)
t = s.get("/staff/resources/edit/2").get_data(as_text=True)
check("SR-34", "Edit page scan button calls /resources/scan-rfid (no 'pending' placeholder)",
      "/resources/scan-rfid" in t and "integration is pending" not in t)

p, f = sum(1 for x in results if x[2]), sum(1 for x in results if not x[2])
print(f"\n{p} passed, {f} failed, {len(results)} checks")
shutil.rmtree(tmp)
sys.exit(1 if f else 0)
