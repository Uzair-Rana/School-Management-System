"""Safepay checkout and webhook: signed events activate the plan; anything else changes nothing."""
import hashlib
import hmac
import json
from unittest import mock

from django.test import override_settings
from rest_framework.test import APIClient

from platform_core import safepay
from platform_core.models import Invoice, Subscription

from .base import ApiTestCase

SECRET = "whsec_test"
SAFEPAY = {"SAFEPAY_API_KEY": "sec_test", "SAFEPAY_WEBHOOK_SECRET": SECRET, "SAFEPAY_ENV": "sandbox"}


def sign(body: bytes, secret=SECRET):
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


def event(tracker, amount, order_id="", type_="payment.succeeded"):
    return {"token": "evt_1", "version": "2.0.0", "type": type_,
            "data": {"tracker": tracker, "state": "TRACKER_ENDED", "amount": amount, "currency": "PKR",
                     "metadata": {"order_id": str(order_id)}}}


@override_settings(**SAFEPAY)
class SafepayTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        school, _ = self.make_school("payco")
        self.schema = school["schema_name"]
        self.school_id = school["id"]
        self.accept("owner@payco.pk", "Owner")
        self.owner = self.school_client(self.schema, "owner@payco.pk")

    def checkout(self, tracker="track_abc"):
        with mock.patch.object(safepay, "_post_json", return_value={"data": {"token": tracker}}) as init:
            r = self.owner.post("/api/billing/checkout", {"plan": "gold", "period": "MONTHLY"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data, init

    def post_webhook(self, payload, signature=None):
        body = json.dumps(payload).encode()
        return APIClient().generic("POST", "/api/webhooks/safepay", body, content_type="application/json",
                                   HTTP_X_SFPY_SIGNATURE=sign(body) if signature is None else signature)

    def sub(self):
        return Subscription.objects.select_related("plan").get(school_id=self.school_id)

    def test_checkout_returns_safepay_url_and_stores_tracker(self):
        data, init = self.checkout()
        self.assertIn("beacon=track_abc", data["payment_url"])
        self.assertIn(f"order_id={data['invoice']['id']}", data["payment_url"])
        sent = init.call_args[0][1]
        self.assertEqual(sent["client"], "sec_test")
        self.assertEqual(str(sent["amount"]), str(float(data["invoice"]["amount"])))
        self.assertEqual(Invoice.objects.get(pk=data["invoice"]["id"]).gateway_tracker, "track_abc")

    def test_signed_payment_activates_plan_once(self):
        data, _ = self.checkout()
        inv = Invoice.objects.get(pk=data["invoice"]["id"])
        r = self.post_webhook(event("track_abc", str(inv.amount)))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["result"], "ok: paid")
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.method, inv.gateway_ref), ("PAID", "SAFEPAY", "track_abc"))
        sub = self.sub()
        self.assertEqual((sub.status, sub.plan.code), ("ACTIVE", "gold"))
        end = sub.current_period_end
        # Safepay retries: the same event again changes nothing.
        r = self.post_webhook(event("track_abc", str(inv.amount)))
        self.assertEqual(r.json()["result"], "ok: already paid")
        self.assertEqual(self.sub().current_period_end, end)

    def test_amount_in_paisa_is_accepted(self):
        data, _ = self.checkout()
        inv = Invoice.objects.get(pk=data["invoice"]["id"])
        r = self.post_webhook(event("track_abc", int(inv.amount * 100)))
        self.assertEqual(r.json()["result"], "ok: paid")

    def test_bad_signature_is_rejected(self):
        data, _ = self.checkout()
        inv = Invoice.objects.get(pk=data["invoice"]["id"])
        r = self.post_webhook(event("track_abc", str(inv.amount)), signature=sign(b"other"))
        self.assertEqual(r.status_code, 401)
        r = self.post_webhook(event("track_abc", str(inv.amount)), signature="")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(Invoice.objects.get(pk=inv.pk).status, "DUE")
        self.assertNotEqual(self.sub().status, "ACTIVE")

    def test_wrong_amount_unknown_tracker_and_other_events_change_nothing(self):
        data, _ = self.checkout()
        inv = Invoice.objects.get(pk=data["invoice"]["id"])
        self.assertEqual(self.post_webhook(event("track_abc", "1")).json()["result"], "ignored: amount mismatch")
        self.assertEqual(self.post_webhook(event("track_zzz", str(inv.amount))).json()["result"],
                         "ignored: unknown invoice")
        r = self.post_webhook(event("track_abc", str(inv.amount), type_="payment.failed"))
        self.assertEqual(r.json()["result"], "ignored: payment.failed")
        # The order id cannot redirect another tracker's payment onto this invoice.
        r = self.post_webhook(event("track_zzz", str(inv.amount), order_id=inv.pk))
        self.assertEqual(r.json()["result"], "ignored: unknown invoice")
        self.assertEqual(Invoice.objects.get(pk=inv.pk).status, "DUE")

    @override_settings(SAFEPAY_WEBHOOK_SECRET="", SAFEPAY_API_KEY="")
    def test_disabled_without_keys(self):
        r = self.owner.post("/api/billing/checkout", {"plan": "gold"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.data["payment_url"])
        self.assertEqual(self.post_webhook(event("track_abc", "1")).status_code, 503)

    def test_gateway_failure_falls_back_to_manual_instructions(self):
        with mock.patch.object(safepay, "_post_json", side_effect=safepay.SafepayError("down")):
            r = self.owner.post("/api/billing/checkout", {"plan": "gold"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.data["payment_url"])
        self.assertTrue(r.data["payment_error"])
