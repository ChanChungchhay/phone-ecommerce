"""Receipts (BR-19, D-16 default): one sequential number per paid order, issued when payment is verified.

The number comes from a locked counter row, taken last in the payment transaction, so two sales never share
a number and a rolled-back sale leaves no gap. The store details are copied onto the receipt as it is issued.
Printing or reprinting only reads the receipt.
"""

from django.db import transaction
from django.utils import timezone

from .models import DocumentSequence, Receipt, StoreProfile

RECEIPT = "RECEIPT"


def format_number(value):
    return f"R-{value:06d}"


@transaction.atomic
def issue_receipt(order, issued_at=None):
    """Idempotent: the first verified payment of an order gets the receipt; later calls return it."""
    existing = Receipt.objects.filter(order=order).first()
    if existing is not None:
        return existing
    DocumentSequence.objects.get_or_create(kind=RECEIPT)
    sequence = DocumentSequence.objects.select_for_update().get(kind=RECEIPT)
    sequence.last_number += 1
    sequence.save(update_fields=["last_number"])
    store = StoreProfile.current()
    return Receipt.objects.create(
        order=order, number=format_number(sequence.last_number), issued_at=issued_at or timezone.now(),
        store_name=store.name, store_address=store.address, store_phone=store.phone, store_note=store.receipt_note,
    )
