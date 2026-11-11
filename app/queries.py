"""Query tiket dengan eager loading untuk mencegah masalah N+1.

`Ticket.to_dict()` membaca relasi vehicle, customer, mechanic, items, dan
events. Tanpa eager loading, setiap tiket memicu beberapa query tambahan.
Helper di sini memuat semuanya dalam jumlah query yang konstan.
"""

from sqlalchemy.orm import joinedload, selectinload

from .models import Ticket, TicketEvent


def ticket_options(detail: bool = False):
    options = [
        joinedload(Ticket.vehicle),
        joinedload(Ticket.customer),
        joinedload(Ticket.mechanic),
        selectinload(Ticket.items),
    ]
    if detail:
        options.append(selectinload(Ticket.events).selectinload(TicketEvent.actor))
    return options


def ticket_query(detail: bool = False):
    """Query dasar tiket yang sudah siap diserialisasi tanpa N+1."""
    return Ticket.query.options(*ticket_options(detail))
