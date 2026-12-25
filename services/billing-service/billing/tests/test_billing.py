import hashlib
import hmac
import json
import time
import uuid

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from rest_framework.test import APIClient

from billing.models import (
    Plan,
    Subscription,
    CheckoutAttempt,
    Payment,
    BillingAuditEvent,
    WebhookEvent,
)

from billing.entitlements import (
    get_subscription,
    get_entitlements,
)

from billing.services import (
    apply_provider_subscription,
    start_checkout,
    sync_provider_transaction,
)
from billing.tasks import publish_subscription_audit_events
from billing import stripe as stripe_client


class BillingTests(TestCase):

    def setUp(self):

        self.workspace_id = uuid.uuid4()
        self.user_id = uuid.uuid4()

        self.free = Plan.objects.create(
            code="free",
            name="Free",
            monthly_price=0,
            max_members=5,
            max_projects=3,
            max_issues=500,
        )

        self.pro = Plan.objects.create(
            code="pro",
            name="Pro",
            monthly_price=900,
            provider_price_id="pri_testpro",
            max_members=15,
            max_projects=20,
        )

        self.client = APIClient()

    def test_workspace_receives_free_plan(self):

        subscription = get_subscription(
            self.workspace_id,
        )

        self.assertEqual(
            subscription.plan.code,
            "free",
        )

        self.assertEqual(
            subscription.status,
            Subscription.Status.FREE,
        )

    def test_free_subscription_is_idempotent(self):

        first = get_subscription(self.workspace_id)

        second = get_subscription(self.workspace_id)

        self.assertEqual(first.id, second.id)

        self.assertEqual(
            Subscription.objects.filter(
                workspace_id=self.workspace_id,
            ).count(),
            1,
        )

    def test_free_entitlements(self):

        data = get_entitlements(
            self.workspace_id,
        )

        self.assertEqual(data["plan"], "free")

        self.assertEqual(
            data["limits"]["max_projects"],
            3,
        )

    def test_subscription_changes_create_a_deduplicated_audit_outbox_event(self):
        subscription = get_subscription(self.workspace_id)
        subscription.provider_subscription_id = "sub_test123"
        subscription.save(update_fields=["provider_subscription_id"])
        now = timezone.now()
        provider_data = {
            "id": "sub_test123",
            "status": "active",
            "customer": "cus_test123",
            "items": {"data": [{"price": {"id": "pri_testpro"}, "quantity": 1}]},
            "current_period_start": int(now.timestamp()),
            "current_period_end": int((now + timedelta(days=30)).timestamp()),
            "cancel_at_period_end": False,
            "canceled_at": None,
        }

        apply_provider_subscription(subscription, provider_data, actor_id=self.user_id)
        apply_provider_subscription(subscription, provider_data, actor_id=self.user_id)

        event = BillingAuditEvent.objects.get()
        self.assertEqual(event.workspace_id, self.workspace_id)
        self.assertEqual(event.event_type, "billing.subscription.updated")
        self.assertEqual(event.payload["actor_id"], str(self.user_id))
        self.assertEqual(event.payload["previous"]["plan"], "free")
        self.assertEqual(event.payload["new"]["plan"], "pro")

    @patch("billing.tasks.redis.Redis.from_url")
    def test_subscription_audit_outbox_publishes_to_redis(self, redis_from_url):
        event = BillingAuditEvent.objects.create(
            workspace_id=self.workspace_id,
            event_type="billing.subscription.updated",
            payload={"workspace_id": str(self.workspace_id)},
        )
        redis_client = redis_from_url.return_value

        publish_subscription_audit_events()

        redis_client.xadd.assert_called_once()
        event.refresh_from_db()
        self.assertIsNotNone(event.published_at)

    def test_expired_subscription_uses_free_plan(self):

        subscription = get_subscription(
            self.workspace_id,
        )

        subscription.plan = self.pro
        subscription.status = Subscription.Status.ACTIVE

        subscription.current_period_end = (
            timezone.now() - timedelta(days=1)
        )

        subscription.save()

        data = get_entitlements(self.workspace_id)

        self.assertEqual(data["plan"], "free")

    @patch("billing.services.stripe.create_checkout")
    def test_checkout_is_reused(self, create_checkout):

        create_checkout.return_value = {
            "id": "cs_test123",
        }

        first = start_checkout(
            self.workspace_id,
            self.user_id,
            "pro",
        )

        second = start_checkout(
            self.workspace_id,
            self.user_id,
            "pro",
        )

        self.assertEqual(first.id, second.id)

        create_checkout.assert_called_once()

        subscription = get_subscription(
            self.workspace_id,
        )

        # Opening checkout is not proof of payment.
        self.assertEqual(
            subscription.status,
            Subscription.Status.FREE,
        )

    @patch("billing.services.stripe.get_subscription")
    @patch("billing.services.stripe.get_transaction")
    def test_completed_payment_activates_plan_once(
        self,
        get_transaction,
        get_provider_subscription,
    ):

        subscription = get_subscription(
            self.workspace_id,
        )

        CheckoutAttempt.objects.create(
            subscription=subscription,
            plan=self.pro,
            expected_price_id="pri_testpro",
            created_by=self.user_id,
            provider_transaction_id="cs_test123",
            status=CheckoutAttempt.Status.OPEN,
        )

        now = timezone.now()

        get_transaction.return_value = {
            "id": "cs_test123",
            "status": "complete",
            "payment_status": "paid",
            "subscription": "sub_test123",
            "line_items": {"data": [{"price": {"id": "pri_testpro"}, "quantity": 1}]},
        }

        get_provider_subscription.return_value = {
            "id": "sub_test123",
            "status": "active",
            "customer": "cus_test123",
            "items": {"data": [{"price": {"id": "pri_testpro"}, "quantity": 1}]},
            "current_period_start": int(now.timestamp()),
            "current_period_end": int((now + timedelta(days=30)).timestamp()),
            "cancel_at_period_end": False,
            "canceled_at": None,
        }

        sync_provider_transaction("cs_test123")
        sync_provider_transaction("cs_test123")

        subscription.refresh_from_db()

        self.assertEqual(
            subscription.status,
            Subscription.Status.ACTIVE,
        )

        self.assertEqual(
            subscription.plan.code,
            "pro",
        )

        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(
            CheckoutAttempt.objects.get(provider_transaction_id="cs_test123").status,
            CheckoutAttempt.Status.COMPLETED,
        )

    @patch("billing.permissions.requests.get")
    def test_member_cannot_start_checkout(
        self,
        workspace_request,
    ):

        self.client.force_authenticate(
            user=SimpleNamespace(
                id=self.user_id,
                is_authenticated=True,
            ),
            token="test-session",
        )

        workspace_request.return_value.status_code = 200

        workspace_request.return_value.json.return_value = {
            "id": str(self.workspace_id),
            "role": "member",
        }

        response = self.client.post(
            (
                f"/api/workspaces/{self.workspace_id}/"
                "checkout/"
            ),
            {"plan": "pro"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            CheckoutAttempt.objects.count(),
            0,
        )

    @patch("billing.permissions.requests.get")
    def test_other_workspace_access_is_denied(
        self,
        workspace_request,
    ):

        self.client.force_authenticate(
            user=SimpleNamespace(
                id=self.user_id,
                is_authenticated=True,
            ),
            token="test-session",
        )

        workspace_request.return_value.status_code = 404

        response = self.client.get(
            (
                f"/api/workspaces/{self.workspace_id}/"
                "subscription/"
            )
        )

        self.assertEqual(response.status_code, 404)

        self.assertEqual(
            Subscription.objects.count(),
            0,
        )

    def test_internal_entitlements_require_credentials(self):

        response = self.client.get(
            (
                f"/api/internal/workspaces/"
                f"{self.workspace_id}/entitlements/"
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_billing_request(self):

        response = self.client.get(
            "/api/plans/",
        )

        self.assertEqual(
            response.status_code,
            401,
        )

    def test_invalid_webhook_signature(self):

        response = self.client.post(
            "/api/webhooks/stripe/",
            {},
            format="json",
            HTTP_STRIPE_SIGNATURE="invalid",
        )

        self.assertEqual(response.status_code, 401)

    @override_settings(
        STRIPE_WEBHOOK_SECRET="test-webhook-secret"
    )
    def test_duplicate_webhooks_are_stored_once(self):

        timestamp = str(int(time.time()))

        payload = {
            "id": "evt_test123",
            "type": "customer.subscription.updated",
            "created": int(time.time()),
            "data": {"object": {"id": "sub_test123"}},
        }

        body = json.dumps(payload).encode()

        signed_body = timestamp.encode() + b"." + body

        signature = hmac.new(
            b"test-webhook-secret",
            signed_body,
            hashlib.sha256,
        ).hexdigest()

        header = f"t={timestamp},v1={signature}"

        for _ in range(2):

            response = self.client.post(
                "/api/webhooks/stripe/",
                data=body,
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE=header,
            )

            self.assertEqual(response.status_code, 200)

        self.assertEqual(
            WebhookEvent.objects.filter(
                event_id="evt_test123",
            ).count(),
            1,
        )


@override_settings(
    STRIPE_SECRET_KEY="sk_test_mock_only",
    STRIPE_API_URL="https://api.stripe.com",
    STRIPE_CHECKOUT_SUCCESS_URL="https://temora.test/billing/success",
    STRIPE_CHECKOUT_CANCEL_URL="https://temora.test/billing/cancel",
)
class StripeTransportTests(TestCase):
    @patch("billing.stripe.requests.request")
    def test_checkout_uses_mocked_stripe_http_request(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.ok = True
        mocked_request.return_value.json.return_value = {
            "id": "cs_test_mock123",
            "url": "https://checkout.stripe.com/c/pay/cs_test_mock123",
        }
        attempt = SimpleNamespace(
            id=uuid.uuid4(),
            expected_price_id="price_test_pro",
            subscription=SimpleNamespace(
                workspace_id=uuid.uuid4(),
                provider_customer_id=None,
            ),
        )

        result = stripe_client.create_checkout(attempt)

        self.assertEqual(result["id"], "cs_test_mock123")
        kwargs = mocked_request.call_args.kwargs
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["url"], "https://api.stripe.com/v1/checkout/sessions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk_test_mock_only")
        self.assertEqual(kwargs["headers"]["Idempotency-Key"], f"temora-checkout-{attempt.id}")
        self.assertEqual(kwargs["data"]["line_items[0][price]"], "price_test_pro")
