"""Booking logic. The agent tools will call these functions.

Each function that changes data runs as one transaction: it either commits
everything or rolls everything back.
"""

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    DOCTOR_SLOT_INDEX,
    PATIENT_SLOT_INDEX,
    Appointment,
    Doctor,
    DoctorSchedule,
    Patient,
)

CLINIC_TZ = ZoneInfo("Asia/Kolkata")
SLOT = timedelta(minutes=30)
MAX_DAYS_AHEAD = 14


class BookingError(Exception):
    """Base class. The message is safe to show to the caller."""


class InvalidInputError(BookingError):
    pass


class InvalidSlotError(BookingError):
    pass


class SlotTakenError(BookingError):
    pass


class PatientBusyError(BookingError):
    pass


class NotFoundError(BookingError):
    pass


def now_ist() -> datetime:
    return datetime.now(CLINIC_TZ)


def normalize_phone(phone: str) -> str:
    """Return a 10 digit Indian mobile number, or raise InvalidInputError."""
    digits = re.sub(r"[\s\-()]", "", phone)
    match = re.fullmatch(r"(?:\+91|91|0)?([6-9]\d{9})", digits)
    if not match:
        raise InvalidInputError("Please give a valid 10 digit mobile number.")
    return match.group(1)


def normalize_name(name: str) -> str:
    """Trim and collapse spaces."""
    cleaned = " ".join(name.split())
    if not 2 <= len(cleaned) <= 100:
        raise InvalidInputError("Please give the patient's name.")
    return cleaned


def _session_starts(schedule: DoctorSchedule, day: date) -> list[datetime]:
    """All slot start times of one working session on a given date."""
    current = datetime.combine(day, schedule.start_time, CLINIC_TZ)
    end = datetime.combine(day, schedule.end_time, CLINIC_TZ)
    starts = []
    while current + SLOT <= end:
        starts.append(current)
        current += SLOT
    return starts


def _grid(db: Session, doctor_id: int, day: date) -> list[datetime]:
    """The doctor's slot grid for a date, booked or not."""
    schedules = db.scalars(
        select(DoctorSchedule)
        .where(
            DoctorSchedule.doctor_id == doctor_id,
            DoctorSchedule.weekday == day.weekday(),
        )
        .order_by(DoctorSchedule.start_time)
    )
    return [start for schedule in schedules for start in _session_starts(schedule, day)]


def _require_doctor(db: Session, doctor_id: int) -> None:
    if db.get(Doctor, doctor_id) is None:
        raise NotFoundError("That doctor was not found.")


def _validate_slot(
    db: Session, doctor_id: int, starts_at: datetime, now: datetime
) -> datetime:
    """Check that starts_at is a bookable slot and return it in clinic time."""
    if starts_at.tzinfo is None:
        raise InvalidSlotError("The appointment time must include a timezone.")
    local = starts_at.astimezone(CLINIC_TZ)
    if local <= now:
        raise InvalidSlotError("That time has already passed.")
    if local.date() > now.astimezone(CLINIC_TZ).date() + timedelta(days=MAX_DAYS_AHEAD):
        raise InvalidSlotError(f"Booking is open for the next {MAX_DAYS_AHEAD} days.")
    # Exact membership rejects 10:15 as well as times outside working hours.
    if local not in _grid(db, doctor_id, local.date()):
        raise InvalidSlotError("The doctor has no slot at that time.")
    return local


def get_available_slots(
    db: Session, doctor_id: int, day: date, now: datetime | None = None
) -> list[datetime]:
    now = now or now_ist()
    _require_doctor(db, doctor_id)
    today = now.astimezone(CLINIC_TZ).date()
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        return []
    day_start = datetime.combine(day, time.min, CLINIC_TZ)
    booked = set(
        db.scalars(
            select(Appointment.starts_at).where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == "booked",
                Appointment.starts_at >= day_start,
                Appointment.starts_at < day_start + timedelta(days=1),
            )
        )
    )
    return [s for s in _grid(db, doctor_id, day) if s > now and s not in booked]


def _commit(db: Session) -> None:
    """Commit, turning a broken booking constraint into a readable error."""
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint = error.orig.diag.constraint_name
        if constraint == DOCTOR_SLOT_INDEX:
            raise SlotTakenError("That slot is already booked.") from error
        if constraint == PATIENT_SLOT_INDEX:
            raise PatientBusyError(
                "This patient already has an appointment at that time."
            ) from error
        raise


def _get_or_create_patient(db: Session, name: str, phone: str) -> Patient:
    key = name.casefold()
    # ON CONFLICT keeps this safe when two requests add the same patient at once.
    db.execute(
        insert(Patient)
        .values(name=name, name_key=key, phone=phone)
        .on_conflict_do_nothing(index_elements=["phone", "name_key"])
    )
    return db.scalars(
        select(Patient).where(Patient.phone == phone, Patient.name_key == key)
    ).one()


def book_appointment(
    db: Session,
    doctor_id: int,
    patient_name: str,
    phone: str,
    starts_at: datetime,
    now: datetime | None = None,
) -> Appointment:
    now = now or now_ist()
    name = normalize_name(patient_name)
    phone = normalize_phone(phone)
    _require_doctor(db, doctor_id)
    local = _validate_slot(db, doctor_id, starts_at, now)
    patient = _get_or_create_patient(db, name, phone)
    # No "is it free?" check here: the unique indexes decide, without a race.
    appointment = Appointment(doctor_id=doctor_id, patient=patient, starts_at=local)
    db.add(appointment)
    _commit(db)
    return appointment


def find_appointments(
    db: Session, patient_name: str, phone: str, now: datetime | None = None
) -> list[Appointment]:
    """Upcoming booked appointments. Both name and phone must match."""
    now = now or now_ist()
    return list(
        db.scalars(
            select(Appointment)
            .join(Appointment.patient)
            .where(
                Patient.phone == normalize_phone(phone),
                Patient.name_key == normalize_name(patient_name).casefold(),
                Appointment.status == "booked",
                Appointment.starts_at > now,
            )
            .order_by(Appointment.starts_at)
        )
    )


def _own_appointment(
    db: Session, appointment_id: int, patient_name: str, phone: str, now: datetime
) -> Appointment:
    """Load an upcoming appointment of this patient and lock its row."""
    appointment = db.scalars(
        select(Appointment)
        .join(Appointment.patient)
        .where(
            Appointment.id == appointment_id,
            Patient.phone == normalize_phone(phone),
            Patient.name_key == normalize_name(patient_name).casefold(),
            Appointment.status == "booked",
            Appointment.starts_at > now,
        )
        .with_for_update(of=Appointment)
    ).one_or_none()
    # Same message for "does not exist" and "not yours", so nothing leaks.
    if appointment is None:
        raise NotFoundError("No upcoming appointment matches those details.")
    return appointment


def reschedule_appointment(
    db: Session,
    appointment_id: int,
    patient_name: str,
    phone: str,
    new_starts_at: datetime,
    new_doctor_id: int | None = None,
    now: datetime | None = None,
) -> Appointment:
    """Move an appointment with a single UPDATE.

    If the new slot is not allowed, the transaction rolls back and the old
    appointment stays exactly as it was. There is no cancel-then-book gap.
    """
    now = now or now_ist()
    appointment = _own_appointment(db, appointment_id, patient_name, phone, now)
    doctor_id = new_doctor_id or appointment.doctor_id
    try:
        _require_doctor(db, doctor_id)
        local = _validate_slot(db, doctor_id, new_starts_at, now)
    except BookingError:
        db.rollback()  # release the row lock
        raise
    appointment.doctor_id = doctor_id
    appointment.starts_at = local
    _commit(db)
    return appointment


def cancel_appointment(
    db: Session,
    appointment_id: int,
    patient_name: str,
    phone: str,
    now: datetime | None = None,
) -> Appointment:
    now = now or now_ist()
    appointment = _own_appointment(db, appointment_id, patient_name, phone, now)
    appointment.status = "cancelled"
    _commit(db)
    return appointment
