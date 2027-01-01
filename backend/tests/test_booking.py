"""Booking logic, tested against a real PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Appointment, Patient
from app.services import booking
from app.services.booking import CLINIC_TZ

# A fixed "now" keeps the tests independent of the real clock. A Monday.
NOW = datetime(2027, 1, 4, 9, 0, tzinfo=CLINIC_TZ)
TUESDAY = date(2027, 1, 5)
SUNDAY = date(2027, 1, 10)

ASHA = ("Ravi Kumar", "9000000001")
MEERA = ("Meera Shah", "9000000002")


def at(hour, minute=0, day=TUESDAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=CLINIC_TZ)


def book(db, doctor_id, who=ASHA, when=None):
    return booking.book_appointment(db, doctor_id, *who, when or at(10), now=NOW)


def snapshot(db, appointment_id):
    """Read the row fresh from the database."""
    db.expire_all()
    row = db.get(Appointment, appointment_id)
    return row.doctor_id, row.starts_at.astimezone(CLINIC_TZ), row.status


# Availability


def test_free_day_has_twelve_slots(db, doctors):
    slots = booking.get_available_slots(db, doctors[0], TUESDAY, now=NOW)

    assert len(slots) == 12
    assert slots[0] == at(10)
    assert slots[5] == at(12, 30)
    assert slots[6] == at(17)
    assert slots[-1] == at(19, 30)


def test_booked_slot_is_not_offered(db, doctors):
    book(db, doctors[0])

    assert at(10) not in booking.get_available_slots(db, doctors[0], TUESDAY, now=NOW)
    assert at(10) in booking.get_available_slots(db, doctors[1], TUESDAY, now=NOW)


def test_no_slots_on_sunday_in_the_past_or_too_far_ahead(db, doctors):
    for day in (SUNDAY, date(2027, 1, 2), date(2027, 1, 19)):
        assert booking.get_available_slots(db, doctors[0], day, now=NOW) == []


def test_todays_passed_slots_are_not_offered(db, doctors):
    now = at(12, 10)

    slots = booking.get_available_slots(db, doctors[0], TUESDAY, now=now)

    assert slots[0] == at(12, 30)


# Booking


@pytest.mark.parametrize(
    "when",
    [
        at(10, 15),  # off the grid
        at(10) + timedelta(seconds=1),
        at(13),  # session has ended
        at(15),  # lunch break
        at(10, day=SUNDAY),
        at(10, day=date(2027, 1, 2)),  # past
        at(10, day=date(2027, 1, 19)),  # more than 14 days ahead
        at(10).replace(tzinfo=None),
    ],
)
def test_rejects_invalid_times(db, doctors, when):
    with pytest.raises(booking.InvalidSlotError):
        book(db, doctors[0], when=when)


@pytest.mark.parametrize("phone", ["12345", "5000000001", "90000000011", "abcdefghij"])
def test_rejects_invalid_phone(db, doctors, phone):
    with pytest.raises(booking.InvalidInputError):
        book(db, doctors[0], who=("Ravi Kumar", phone))


def test_same_slot_cannot_be_booked_twice(db, doctors):
    book(db, doctors[0])

    with pytest.raises(booking.SlotTakenError):
        book(db, doctors[0], who=MEERA)


def test_patient_cannot_be_with_two_doctors_at_once(db, doctors):
    book(db, doctors[0])

    # Same person, written differently.
    with pytest.raises(booking.PatientBusyError):
        book(db, doctors[1], who=("  ravi   KUMAR ", "+91 90000-00001"))


def test_family_members_sharing_a_phone_can_book_the_same_time(db, doctors):
    book(db, doctors[0])

    book(db, doctors[1], who=("Sita Kumar", ASHA[1]))


def test_failed_booking_leaves_no_new_patient(db, doctors):
    book(db, doctors[0])

    with pytest.raises(booking.SlotTakenError):
        book(db, doctors[0], who=MEERA)

    assert db.scalar(select(func.count()).select_from(Patient)) == 1


def _book_together(engine, requests):
    """Run bookings in parallel threads, each with its own connection."""
    barrier = Barrier(len(requests))

    def attempt(request):
        doctor_id, who = request
        with Session(engine) as session:
            barrier.wait()
            try:
                book(session, doctor_id, who=who)
                return "booked"
            except booking.BookingError as error:
                return type(error).__name__

    with ThreadPoolExecutor(len(requests)) as pool:
        return sorted(pool.map(attempt, requests))


def test_simultaneous_bookings_of_one_slot(engine, db, doctors):
    results = _book_together(engine, [(doctors[0], ASHA), (doctors[0], MEERA)])

    assert results == ["SlotTakenError", "booked"]


def test_simultaneous_bookings_by_one_patient(engine, db, doctors):
    results = _book_together(engine, [(doctors[0], ASHA), (doctors[1], ASHA)])

    assert results == ["PatientBusyError", "booked"]


# The database enforces the rules even when the booking functions are bypassed


@pytest.mark.parametrize(
    ("doctor_index", "patient_index", "when", "constraint"),
    [
        (0, 1, at(10), "uq_appointments_doctor_slot"),
        (1, 0, at(10), "uq_appointments_patient_slot"),
        (1, 1, at(10, 15), "ck_appointments_starts_on_grid"),
    ],
)
def test_database_constraints(
    db, doctors, doctor_index, patient_index, when, constraint
):
    first = book(db, doctors[0])
    other = book(db, doctors[2], who=MEERA, when=at(11))
    patients = [first.patient_id, other.patient_id]

    db.add(
        Appointment(
            doctor_id=doctors[doctor_index],
            patient_id=patients[patient_index],
            starts_at=when,
        )
    )
    with pytest.raises(IntegrityError) as error:
        db.commit()

    assert error.value.orig.diag.constraint_name == constraint


# Find, reschedule, cancel


def test_find_needs_matching_name_and_phone(db, doctors):
    appointment = book(db, doctors[0])

    found = booking.find_appointments(db, *ASHA, now=NOW)

    assert [a.id for a in found] == [appointment.id]
    assert booking.find_appointments(db, "Meera Shah", ASHA[1], now=NOW) == []
    assert booking.find_appointments(db, ASHA[0], MEERA[1], now=NOW) == []


def test_reschedule_moves_the_appointment(db, doctors):
    appointment = book(db, doctors[0])

    booking.reschedule_appointment(db, appointment.id, *ASHA, at(17), now=NOW)

    assert snapshot(db, appointment.id) == (doctors[0], at(17), "booked")
    assert at(10) in booking.get_available_slots(db, doctors[0], TUESDAY, now=NOW)


def test_reschedule_to_taken_slot_keeps_old_appointment(db, doctors):
    appointment = book(db, doctors[0])
    book(db, doctors[0], who=MEERA, when=at(11))

    with pytest.raises(booking.SlotTakenError):
        booking.reschedule_appointment(db, appointment.id, *ASHA, at(11), now=NOW)

    assert snapshot(db, appointment.id) == (doctors[0], at(10), "booked")


def test_reschedule_into_own_busy_time_keeps_old_appointment(db, doctors):
    appointment = book(db, doctors[0])
    book(db, doctors[1], when=at(11))

    with pytest.raises(booking.PatientBusyError):
        booking.reschedule_appointment(db, appointment.id, *ASHA, at(11), now=NOW)

    assert snapshot(db, appointment.id) == (doctors[0], at(10), "booked")


def test_reschedule_off_grid_keeps_old_appointment(db, doctors):
    appointment = book(db, doctors[0])

    with pytest.raises(booking.InvalidSlotError):
        booking.reschedule_appointment(db, appointment.id, *ASHA, at(11, 15), now=NOW)

    assert snapshot(db, appointment.id) == (doctors[0], at(10), "booked")


def test_cancel_frees_the_slot(db, doctors):
    appointment = book(db, doctors[0])

    booking.cancel_appointment(db, appointment.id, *ASHA, now=NOW)

    assert snapshot(db, appointment.id)[2] == "cancelled"
    book(db, doctors[0], who=MEERA)


def test_cannot_change_someone_elses_appointment(db, doctors):
    appointment = book(db, doctors[0])

    with pytest.raises(booking.NotFoundError):
        booking.cancel_appointment(db, appointment.id, *MEERA, now=NOW)
    with pytest.raises(booking.NotFoundError):
        booking.reschedule_appointment(db, appointment.id, *MEERA, at(17), now=NOW)

    assert snapshot(db, appointment.id) == (doctors[0], at(10), "booked")
