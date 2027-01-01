"""Load the demo clinic. All data is fake. Run: python -m app.seed"""

from datetime import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ClinicInfo, Doctor, DoctorSchedule, Service
from app.db.session import engine

SESSIONS = [(time(10, 0), time(13, 0)), (time(17, 0), time(20, 0))]
WORKING_DAYS = range(6)  # Monday to Saturday

DOCTORS = [
    ("Dr. Asha Verma", "General Physician"),
    ("Dr. Rohan Mehta", "Dentist"),
    ("Dr. Neha Iyer", "Pediatrician"),
]

SERVICES = [
    ("General consultation", 400),
    ("Dental check-up", 500),
    ("Child health consultation", 600),
]


def seed(db: Session) -> bool:
    """Insert the demo data once. Returns False if it is already there."""
    if db.scalars(select(ClinicInfo)).first():
        return False
    db.add(
        ClinicInfo(
            name="Sunrise Demo Clinic",
            address="12 Example Road, Demo Nagar, Pune (fictional)",
            phone="00000 00000",
            timings="Monday to Saturday, 10 AM to 1 PM and 5 PM to 8 PM. "
            "Closed on Sunday.",
        )
    )
    db.add_all(Service(name=name, fee_inr=fee) for name, fee in SERVICES)
    for name, specialty in DOCTORS:
        schedules = [
            DoctorSchedule(weekday=day, start_time=start, end_time=end)
            for day in WORKING_DAYS
            for start, end in SESSIONS
        ]
        db.add(Doctor(name=name, specialty=specialty, schedules=schedules))
    db.commit()
    return True


if __name__ == "__main__":
    with Session(engine) as db:
        print("Demo data added." if seed(db) else "Demo data already present.")
