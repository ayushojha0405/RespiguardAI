import os

from werkzeug.security import generate_password_hash

from app import User, app, db

# Pre-defined list of authorized doctors.
# Set SEED_DOCTOR_PASSWORD in your environment or flask-backend/.env before running.
DEFAULT_PASSWORD = os.environ.get("SEED_DOCTOR_PASSWORD")
if not DEFAULT_PASSWORD:
    raise SystemExit("Please set SEED_DOCTOR_PASSWORD before running seed_db.py.")

DOCTOR_USERNAMES = [
    "dr_smith",
    "dr_jones",
    "dr_patel",
    "dr_williams",
    "dr_brown",
    "dr_davis",
    "dr_miller",
    "dr_wilson",
    "dr_moore",
    "dr_taylor",
]

with app.app_context():
    print("Seeding database with doctor accounts...")
    for username in DOCTOR_USERNAMES:
        if not User.query.filter_by(username=username).first():
            hashed_pw = generate_password_hash(DEFAULT_PASSWORD, method="pbkdf2:sha256")
            db.session.add(User(username=username, password_hash=hashed_pw, role="doctor"))
            print(f"Added {username}")
        else:
            print(f"Skipped {username} (already exists)")
    db.session.commit()
    print("Database seeding complete!")
