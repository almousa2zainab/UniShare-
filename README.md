# UniShare

A smart management system for laboratory equipment and AI graduation projects. It uses RFID technology to track equipment and manage borrowing and returns, while enabling staff to manage resources, users, records, and reports efficiently.

---

## Team Members

1. Lara Hashem Alalmaei
2. Refah Abdulaziz Alsubiey
3. Shoug Bandar AlMaymuni
4. Zainab Mohammed Almousa
5. Heba Saleh Albenmousa
6. Layan Mubarak Alotaibi
7. Moneerh Naif ALHAYDHAL

---

## Requirements

Before running the project, make sure you have installed:

1. **Python 3.14** – Select **Add Python to PATH** during installation.
2. **Git** – To clone the project repository.
3. **Visual Studio Code (VS Code)** – To open and manage the project.
4. **SQLite Viewer Extension** (Optional) – To view database tables.

---

## How to Download and Open the Project

1. Open Visual Studio Code.
2. Open the terminal by selecting **Terminal → New Terminal**.
3. Clone the project repository:

```bash
git clone https://github.com/almousa2zainab/UniShare-.git
```

4. Navigate to the project folder:

```bash
cd UniShare-
```

---

## How to Set Up the Project

1. Create a virtual environment:

```bash
py -3.14 -m venv venv
```

2. Activate the virtual environment:

```bash
venv\Scripts\activate
```

3. Install the required Python libraries:

```bash
pip install -r requirements.txt
```

Wait until all required packages are installed successfully.

---

## How to Run the Website

1. Make sure the virtual environment is activated.
2. Run the application:

```bash
python app.py
```

3. Open your web browser.
4. Visit:

http://127.0.0.1:5000

The UniShare website should now be running locally.

**Important:** Keep the VS Code terminal open while using the website. To stop the application, press `Ctrl + C` in the terminal.

---

## How to View Database Tables in VS Code

To view the database tables and their records more clearly, you can install the SQLite Viewer extension.

1. Open Visual Studio Code.
2. Click on **Extensions** in the left sidebar.
3. Search for **SQLite Viewer**.
4. Install the extension.
5. Open the project folder.
6. Locate the database file (`unishare.db`).
7. Open the database file in VS Code.
8. Select a table to view its columns and records.

**Note:** SQLite Viewer is optional. It is only used to inspect database tables and is not required to run the website.

---

## Test Accounts

Use the following accounts to access the system:

| Role | Email | Password |
|---|---|---|
| Student | z.almousa@gmail.com | Z1234 |
| Staff | m.alotibi@gmail.com | M1234 |
| Admin | s.alqahtani@gmail.com | S1234 |

---

## Rules for the Team

- Work on your own branch:

```bash
git checkout -b your-name-feature
```

- Merge changes through pull requests.
- Keep the route function names `student_home`, `staff_home`, and `admin_home` in `app.py`.
- Start each protected page with a role check. If `session.get("role")` is not the required role, redirect to `login`.
- Do not edit `login.html` or `style.css`. Use your own CSS file.
- **Do not run `database.py` once real data exists.** It deletes and recreates all tables.

---

## Project Color Palette

| Color | Hex Code |
|---|---|
| Navy | `#0f2557` |
| Purple | `#6c5ce7` |
| Lavender | `#8b7bff` |
| Mid Blue | `#2a2f8f` |
| Text | `#1c1f33` |
| Muted | `#6b7280` |
| Background | `#f6f4fd` |
| Secondary Background | `#ebe7fb` |

**Font:** Segoe UI, Arial, sans-serif.

---

## Project Repository

GitHub: https://github.com/almousa2zainab/UniShare-.git 