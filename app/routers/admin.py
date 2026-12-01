# ------------------------------------------------------------------ fleet calendar
@router.get("/calendar")
def fleet_calendar(start: date, end: date, db: Session = Depends(get_db)):
    """Which car is taken on which days between `start` and `end`, for the dashboard calendar.

    pending = a booking request waiting for the admin; rented = an accepted, ongoing or completed booking,
    or a walk-in rental recorded on the Transactions page (these block the car on the customer side too).
    """
    if end < start or (end - start).days > 62:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a range of at most two months.")
    vehicles = db.scalars(select(Vehicle).where(is_real_vehicle()).order_by(Vehicle.make, Vehicle.model, Vehicle.plate_number)).all()
    ids = [v.id for v in vehicles]
    taken = (BookingStatus.pending, BookingStatus.accepted, BookingStatus.ongoing, BookingStatus.completed)
    bookings = db.scalars(
        booking_svc.booking_query().where(
            Booking.vehicle_id.in_(ids),
            Booking.status.in_(taken),
            Booking.start_date <= end,
            or_(
                Booking.end_date >= start,
                and_(Booking.status == BookingStatus.ongoing, Booking.end_date < start),
                and_(Booking.status == BookingStatus.completed, Booking.released_at.is_(None)),
            ),
        )
    ).all()
    entries = [
        {
            "vehicle_id": b.vehicle_id, "start_date": b.start_date, "end_date": b.end_date,
            "start_at": booking_svc.booking_interval(b)[0], "end_at": booking_svc.booking_interval(b)[1],
            "kind": "pending" if b.status == BookingStatus.pending else "rented", "status": b.status.value,
            "customer": b.customer.full_name, "booking_id": b.id, "transaction_id": None,
            "phone": b.customer.phone, "email": b.customer.email, "verification": b.customer.verification_status,
            "pickup_time": b.pickup_time, "return_time": b.return_time, "service_type": b.service_type,
            "destination": b.destination_to, "pickup_location": b.pickup_location,
            "staff": b.assigned_staff.full_name if b.assigned_staff else None,
            "actual_return_date": b.actual_return_date, "late_return": b.late_return, "notes": b.notes,
            "released_at": b.released_at,
            "requested_at": b.created_at,
        }
        for b in bookings
    ]

    # Walk-in rentals recorded on the Transactions page block the car too, the same as on the customer side.
    # A walk-in covers whole days: from midnight on its start date to midnight after its end date.
    walk_ins = db.scalars(
        select(WalkInTransaction).where(
            WalkInTransaction.vehicle_id.in_(ids),
            WalkInTransaction.start_date <= end,
            WalkInTransaction.end_date >= start,
        )
    ).all()
    entries += [
        {
            "vehicle_id": w.vehicle_id, "start_date": w.start_date, "end_date": w.end_date,
            "start_at": datetime.combine(w.start_date, time.min),
            "end_at": datetime.combine(w.end_date + timedelta(days=1), time.min),
            "kind": "rented", "status": "recorded",
            "customer": w.customer_name, "booking_id": None, "transaction_id": w.id,
            "phone": w.customer_phone, "email": None, "verification": None,
            "pickup_time": None, "return_time": None, "service_type": w.service_type,
            "destination": w.destination, "pickup_location": None, "staff": None,
            "actual_return_date": None, "late_return": False, "notes": w.notes,
            "released_at": None, "requested_at": w.created_at,
        }
        for w in walk_ins
        if w.vehicle_id is not None
    ]

    return {
        "vehicles": [
            {
                "id": v.id, "name": v.name, "plate_number": v.plate_number, "status": v.status.value, "year": v.year,
                "category": v.category, "description": v.description, "image_url": v.image_url,
            }
            for v in vehicles
        ],
        "entries": entries,
    }
