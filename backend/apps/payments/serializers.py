from django.core import signing
from django.urls import reverse
from rest_framework import serializers

from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    order_id = serializers.IntegerField(source="order.id", read_only=True)
    order_status = serializers.CharField(source="order.status", read_only=True)
    public_invoice_url = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "payment_id",
            "employee",
            "employee_name",
            "order",
            "order_id",
            "order_status",
            "amount",
            "status",
            "payment_method",
            "billing_month",
            "invoice_number",
            "public_invoice_url",
            "notes",
            "paid_at",
            "ssl_session_key",
            "gateway_transaction_id",
            "validation_id",
            "gateway_status",
            "refunded_amount",
            "refund_fee",
            "refunded_at",
            "refund_note",
            "date",
            "updated_at",
        ]
        read_only_fields = [
            "payment_id",
            "invoice_number",
            "public_invoice_url",
            "paid_at",
            "ssl_session_key",
            "gateway_transaction_id",
            "validation_id",
            "gateway_status",
            "refunded_amount",
            "refund_fee",
            "refunded_at",
            "date",
            "updated_at",
        ]

    def get_public_invoice_url(self, obj):
        token = signing.dumps({"payment_id": obj.id}, salt="payment-invoice-download")
        path = reverse("payment-invoice-public", kwargs={"pk": obj.id})
        request = self.context.get("request")
        url = f"{path}?token={token}"
        if not request:
            return url
        try:
            return request.build_absolute_uri(url)
        except Exception:
            return url
