"""Database tables.

Booking rules that must never be broken live here as constraints, so they hold
even if application code has a bug or two requests arrive at the same moment.
"""

from datetime import datetime, time

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Predictable constraint names, used to tell apart the errors they raise.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}

DOCTOR_SLOT_INDEX = "uq_appointments_doctor_slot"
PATIENT_SLOT_INDEX = "uq_appointments_patient_slot"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class ClinicInfo(Base):
    __tablename__ = "clinic_info"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(20))
    timings: Mapped[str] = mapped_column(String(200))


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    fee_inr: Mapped[int]


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    specialty: Mapped[str] = mapped_column(String(100))

    schedules: Mapped[list["DoctorSchedule"]] = relationship(
        back_populates="doctor", cascade="all, delete-orphan"
    )


class DoctorSchedule(Base):
    """One working session of a doctor on a weekday, in clinic local time."""

    __tablename__ = "doctor_schedules"
    __table_args__ = (
        UniqueConstraint("doctor_id", "weekday", "start_time"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("start_time < end_time", name="start_before_end"),
        CheckConstraint(
            "EXTRACT(MINUTE FROM start_time) IN (0, 30)"
            " AND EXTRACT(SECOND FROM start_time) = 0",
            name="start_on_grid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    weekday: Mapped[int]  # 0 = Monday, 6 = Sunday
    start_time: Mapped[time]
    end_time: Mapped[time]

    doctor: Mapped[Doctor] = relationship(back_populates="schedules")


class Patient(Base):
    """A person is identified by phone and name: families often share a phone."""

    __tablename__ = "patients"
    __table_args__ = (UniqueConstraint("phone", "name_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_key: Mapped[str] = mapped_column(String(100))  # lowercased, for matching
    phone: Mapped[str] = mapped_column(String(10))


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("status IN ('booked', 'cancelled')", name="status_valid"),
        # Every start is on a :00 or :30 boundary. With equal 30-minute slots,
        # two appointments then overlap only if they start at the same instant,
        # which is what makes the two unique indexes below sufficient.
        CheckConstraint(
            "MOD(EXTRACT(EPOCH FROM starts_at), 1800) = 0", name="starts_on_grid"
        ),
        # Partial indexes: cancelled rows do not block the slot.
        Index(
            DOCTOR_SLOT_INDEX,
            "doctor_id",
            "starts_at",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
        Index(
            PATIENT_SLOT_INDEX,
            "patient_id",
            "starts_at",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="booked")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    doctor: Mapped[Doctor] = relationship()
    patient: Mapped[Patient] = relationship()
