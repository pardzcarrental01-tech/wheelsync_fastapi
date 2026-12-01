"""Transactions are payment records only. This module no longer marks cars Rented or blocks bookings.

It only clears the Rented status that an older version set automatically from recorded transactions, so cars
do not stay Rented by mistake. Cars the admin set by hand are never touched.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Booking, BookingStatus, Vehicle, VehicleStatus
from ..realtime import hub


def sync_rented_status(db: Session) -> int:
    """Clear the automatic Rented status left by older versions. Returns how many cars changed."""
    on_online_rental = set(db.scalars(select(Booking.vehicle_id).where(Booking.status == BookingStatus.ongoing)))

    changed = 0
    for vehicle in db.scalars(select(Vehicle).where(Vehicle.auto_rented.is_(True))):
        if vehicle.status == VehicleStatus.rented and vehicle.id not in on_online_rental:
            vehicle.status = VehicleStatus.available
        vehicle.auto_rented = False
        changed += 1
    if changed:
        db.commit()
        hub.publish("bookings")
    return changed
