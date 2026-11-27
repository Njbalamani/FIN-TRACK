import hashlib
from pathlib import Path

from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import ExpenseRecord, ReceiptAttachment


class ReceiptUploadError(ValueError):
    def __init__(self, message, field="file"):
        super().__init__(message)
        self.field = field


def save_receipt(user, uploaded, expense_id=None):
    content_type = (getattr(uploaded, "content_type", "") or "").lower()
    if content_type not in ReceiptAttachment.ALLOWED_CONTENT_TYPES:
        raise ReceiptUploadError("Use a JPEG, PNG, or PDF file.")
    if uploaded.size > ReceiptAttachment.MAX_UPLOAD_BYTES:
        raise ReceiptUploadError("Receipt files must be 5 MB or smaller.")
    checksum = hashlib.sha256(uploaded.read()).hexdigest()
    uploaded.seek(0)
    expense = None
    if expense_id not in (None, ""):
        expense = ExpenseRecord.objects.filter(user=user, pk=expense_id).first()
        if expense is None:
            raise ReceiptUploadError("Unknown expense for this account.", field="expense")
    if ReceiptAttachment.objects.filter(user=user, checksum=checksum).exists():
        raise ReceiptUploadError("This receipt was already uploaded.")
    with transaction.atomic():
        receipt = ReceiptAttachment.objects.create(
            user=user,
            expense=expense,
            file=uploaded,
            original_name=Path(uploaded.name).name[:255],
            content_type=content_type,
            size=uploaded.size,
            checksum=checksum,
        )
    return receipt


def delete_receipt(user, receipt_id):
    receipt = get_object_or_404(ReceiptAttachment, pk=receipt_id, user=user)
    receipt.file.delete(save=False)
    receipt.delete()
    return receipt
