from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, parse_uuid
from ..models import Booking, BookingStatus, Profile, UserRole
from ..services import audit
from ..services import notifications as notes

# A booking can be cancelled while it is still a request, or before the rental has started.
# Ongoing and completed rentals are not cancelled.
CANCELLABLE = (BookingStatus.pending, BookingStatus.rejected, BookingStatus.accepted)

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.post("/{booking_id}/cancel")
def cancel_booking(booking_id: str, actor: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    """Cancel a booking. An admin can cancel any booking. A customer can cancel only their own booking."""
    booking = db.get(Booking, parse_uuid(booking_id, "Booking"))
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Booking not found")

    is_admin = actor.role == UserRole.admin
    is_owner = actor.role == UserRole.customer and booking.customer_id == actor.id
    if not (is_admin or is_owner):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only cancel your own bookings.")

    if booking.status not in CANCELLABLE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This booking can't be cancelled now. Ongoing and completed rentals must be handled at the Pardz office.",
        )

    customer_name = booking.customer.full_name
    vehicle = f"{booking.vehicle.make} {booking.vehicle.model}"
    dates = f"{booking.start_date} to {booking.end_date}"

    booking.status = BookingStatus.cancelled
    booking.decided_by = actor.id
    booking.decided_at = datetime.now(timezone.utc)

    notified = []
    if is_admin:
        notes.add_notification(
            db, booking.customer_id, "Booking cancelled",
            f"Your booking for {vehicle} ({dates}) was cancelled by Pardz Car Rental.",
            kind="booking_status", booking_id=booking.id,
        )
        notified.append(booking.customer_id)
    else:
        # The customer cancelled: tell every admin so they know the car is free again.
        admin_ids = db.scalars(select(Profile.id).where(Profile.role == UserRole.admin)).all()
        for admin_id in admin_ids:
            notes.add_notification(
                db, admin_id, "Customer cancelled a booking",
                f"{customer_name} cancelled the booking for {vehicle} ({dates}).",
                kind="booking_status", booking_id=booking.id,
            )
            notified.append(admin_id)

    if booking.assigned_staff_id:
        notes.add_notification(
            db, booking.assigned_staff_id, "Booking cancelled",
            f"The booking for {customer_name} ({vehicle}, {dates}) was cancelled. You no longer need to prepare it.",
            kind="booking_status", booking_id=booking.id,
        )
        notified.append(booking.assigned_staff_id)

    db.commit()
    notes.publish_after_commit(True, notified)
    audit.record(
        db, actor, "booking.cancel",
        f"{'Cancelled' if is_admin else 'Customer cancelled'} booking of {customer_name} ({vehicle}, {dates})",
        entity="booking", entity_id=booking.id,
    )
    return {"status": "cancelled"}
