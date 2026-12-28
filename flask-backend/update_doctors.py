import json
import os
import sys

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
sys.path.append(BASE_DIR)
from app import User, app, db  # noqa: E402

DEFAULT_PASSWORD = os.environ.get("SEED_DOCTOR_PASSWORD")
if not DEFAULT_PASSWORD:
    raise SystemExit("Please set SEED_DOCTOR_PASSWORD before running update_doctors.py.")

json_path = os.path.join(os.path.dirname(BASE_DIR), "src", "DoctorData.json")
with open(json_path, "r", encoding="utf-8") as f:
    doctors = json.load(f)

with app.app_context():
    for doc in doctors:
        username = doc["username"]
        password = doc.get("password") or DEFAULT_PASSWORD
        hashed_pw = generate_password_hash(password, method="pbkdf2:sha256")

        user = User.query.filter_by(username=username).first()
        if user:
            user.password_hash = hashed_pw
            print(f"Updated {username}")
        else:
            db.session.add(User(username=username, password_hash=hashed_pw, role="doctor"))
            print(f"Added {username}")

    db.session.commit()
    print("Database sync complete!")
