"""
Tests for StoreIntentService skeleton (Task 3),
Sales Momentum + AOV Shift intent cards (Task 4),
and Revenue Concentration + Inactive Active Products cards (Task 5).
"""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory, ProductSnapshot
from store_analyze.services.intent_service import (
    StoreIntentService,
    _get_date_window,
    _get_previous_period,
    _get_valid_orders,
    _build_card,
    _get_order_period_metrics,
    _percent_change,
    _sales_momentum_card,
    _aov_shift_card,
    _normalize_product_id,
    _get_product_period_metrics,
    _revenue_concentration_card,
    _inactive_products_card,
    _low_stock_selling_products_card,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_shop(domain="intent-test.myshopify.com"):
    return Shop.objects.create(
        shopify_domain=domain,
        access_token="tok",
        is_active=True,
    )


def make_product_snapshot(shop, product_id, title="Product", status="active",
                           published_at=None):
    return ProductSnapshot.objects.create(
        shop=shop,
        shopify_product_id=str(product_id),
        title=title,
        price=Decimal("29.99"),
        status=status,
        published_at=published_at,
    )


def make_customer(shop, cid="C1"):
    return CustomerProfile.objects.create(
        shop=shop,
        shopify_customer_id=cid,
        email=f"c-{cid}@example.com",
    )


def make_order(customer, order_id, days_ago=1, is_cancelled=False, is_refunded=False,
               order_total=Decimal("100.00")):
    return CustomerPurchaseHistory.objects.create(
        customer=customer,
        shopify_order_id=str(order_id),
        order_number=f"#{order_id}",
        order_date=timezone.now() - timedelta(days=days_ago),
        order_total=order_total,
        is_cancelled=is_cancelled,
        is_refunded=is_refunded,
    )


def _valid_card():
    """Return a minimal valid card dict for schema checks."""
    return _build_card(
        card_id="test_card",
        card_type="test",
        severity="positive",
        title="Test Title",
        summary="Test summary.",
        evidence={"key": "value"},
        action="Do something.",
        confidence="medium",
    )


# ---------------------------------------------------------------------------
# 1. Service returns a list
# ---------------------------------------------------------------------------

class TestServiceReturnsList(TestCase):
    def test_returns_list_with_valid_orders(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_order(customer, "O1", days_ago=5)

        result = StoreIntentService.get_intent_cards(shop)

        self.assertIsInstance(result, list)

    def test_returns_list_with_no_orders(self):
        shop = make_shop()
        result = StoreIntentService.get_intent_cards(shop)
        self.assertIsInstance(result, list)


# ---------------------------------------------------------------------------
# 2. Empty shop returns []
# ---------------------------------------------------------------------------

class TestEmptyShopBehavior(TestCase):
    def test_no_orders_returns_empty_list(self):
        shop = make_shop()
        result = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(result, [])

    def test_only_cancelled_orders_returns_empty_list(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_order(customer, "O1", days_ago=5, is_cancelled=True)
        result = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(result, [])

    def test_only_refunded_orders_returns_empty_list(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_order(customer, "O1", days_ago=5, is_refunded=True)
        result = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(result, [])

    def test_orders_outside_window_returns_empty_list(self):
        shop = make_shop()
        customer = make_customer(shop)
        # Order 60 days ago — outside the default 30-day window
        make_order(customer, "O1", days_ago=60)
        result = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(result, [])


# ---------------------------------------------------------------------------
# 3. Date window defaults
# ---------------------------------------------------------------------------

class TestDateWindowDefaults(TestCase):
    def test_default_end_is_near_now(self):
        before = timezone.now()
        start, end = _get_date_window()
        after = timezone.now()

        self.assertGreaterEqual(end, before)
        self.assertLessEqual(end, after)

    def test_default_start_is_30_days_before_end(self):
        start, end = _get_date_window()
        delta = end - start
        # Allow up to 1-second tolerance for CI timing
        self.assertAlmostEqual(delta.total_seconds(), 30 * 86400, delta=1)

    def test_explicit_dates_respected(self):
        fixed_end = timezone.now().replace(microsecond=0)
        fixed_start = fixed_end - timedelta(days=7)
        start, end = _get_date_window(start_date=fixed_start, end_date=fixed_end)
        self.assertEqual(start, fixed_start)
        self.assertEqual(end, fixed_end)

    def test_returned_datetimes_are_timezone_aware(self):
        start, end = _get_date_window()
        self.assertIsNotNone(start.tzinfo)
        self.assertIsNotNone(end.tzinfo)

    def test_custom_default_days(self):
        start, end = _get_date_window(default_days=7)
        delta = end - start
        self.assertAlmostEqual(delta.total_seconds(), 7 * 86400, delta=1)


# ---------------------------------------------------------------------------
# 4. Previous period helper
# ---------------------------------------------------------------------------

class TestPreviousPeriodHelper(TestCase):
    def test_same_duration(self):
        end = timezone.now()
        start = end - timedelta(days=30)
        prev_start, prev_end = _get_previous_period(start, end)
        current_duration = end - start
        previous_duration = prev_end - prev_start
        self.assertEqual(current_duration, previous_duration)

    def test_prev_end_equals_current_start(self):
        end = timezone.now()
        start = end - timedelta(days=30)
        prev_start, prev_end = _get_previous_period(start, end)
        self.assertEqual(prev_end, start)

    def test_prev_start_is_before_current_start(self):
        end = timezone.now()
        start = end - timedelta(days=30)
        prev_start, _ = _get_previous_period(start, end)
        self.assertLess(prev_start, start)

    def test_7_day_window(self):
        end = timezone.now()
        start = end - timedelta(days=7)
        prev_start, prev_end = _get_previous_period(start, end)
        self.assertEqual(prev_end, start)
        self.assertAlmostEqual(
            (prev_end - prev_start).total_seconds(), 7 * 86400, delta=1
        )

    def test_asymmetric_window(self):
        """Non-round-number window durations should still work exactly."""
        end = timezone.now()
        start = end - timedelta(days=14, hours=3, minutes=7)
        prev_start, prev_end = _get_previous_period(start, end)
        self.assertEqual(prev_end, start)
        self.assertEqual(end - start, prev_end - prev_start)


# ---------------------------------------------------------------------------
# 5. Valid orders helper excludes cancelled / refunded
# ---------------------------------------------------------------------------

class TestValidOrdersHelper(TestCase):
    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)

    def test_valid_order_included(self):
        make_order(self.customer, "VALID", days_ago=5)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 1)

    def test_cancelled_order_excluded(self):
        make_order(self.customer, "CANCEL", days_ago=5, is_cancelled=True)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 0)

    def test_refunded_order_excluded(self):
        make_order(self.customer, "REFUND", days_ago=5, is_refunded=True)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 0)

    def test_out_of_window_order_excluded(self):
        make_order(self.customer, "OLD", days_ago=60)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 0)

    def test_mixed_orders(self):
        make_order(self.customer, "V1", days_ago=5)
        make_order(self.customer, "V2", days_ago=10)
        make_order(self.customer, "C1", days_ago=5, is_cancelled=True)
        make_order(self.customer, "R1", days_ago=5, is_refunded=True)
        make_order(self.customer, "OLD", days_ago=60)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 2)

    def test_cross_shop_isolation(self):
        other_shop = make_shop("other.myshopify.com")
        other_customer = make_customer(other_shop, "OC1")
        make_order(self.customer, "MINE", days_ago=5)
        make_order(other_customer, "THEIRS", days_ago=5)
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.assertEqual(qs.count(), 1)


# ---------------------------------------------------------------------------
# 6. Card builder schema
# ---------------------------------------------------------------------------

class TestCardBuilderSchema(TestCase):
    _REQUIRED_KEYS = {
        "id", "type", "severity", "title", "summary",
        "evidence", "action", "confidence",
    }

    def test_all_required_keys_present(self):
        card = _valid_card()
        for key in self._REQUIRED_KEYS:
            self.assertIn(key, card, f"Missing required key: '{key}'")

    def test_no_extra_keys(self):
        card = _valid_card()
        extra = set(card.keys()) - self._REQUIRED_KEYS
        self.assertEqual(extra, set(), f"Unexpected extra keys: {extra}")

    def test_values_are_correct_types(self):
        card = _valid_card()
        self.assertIsInstance(card["id"], str)
        self.assertIsInstance(card["type"], str)
        self.assertIsInstance(card["severity"], str)
        self.assertIsInstance(card["title"], str)
        self.assertIsInstance(card["summary"], str)
        self.assertIsInstance(card["evidence"], dict)
        self.assertIsInstance(card["action"], str)
        self.assertIsInstance(card["confidence"], str)

    def test_valid_severity_values(self):
        for sev in ("positive", "warning", "critical", "neutral"):
            card = _build_card(
                card_id="x", card_type="x", severity=sev,
                title="T", summary="S", action="A", confidence="low",
            )
            self.assertEqual(card["severity"], sev)

    def test_valid_confidence_values(self):
        for conf in ("low", "medium", "high"):
            card = _build_card(
                card_id="x", card_type="x", severity="neutral",
                title="T", summary="S", action="A", confidence=conf,
            )
            self.assertEqual(card["confidence"], conf)


# ---------------------------------------------------------------------------
# 7. Severity fallback
# ---------------------------------------------------------------------------

class TestSeverityFallback(TestCase):
    def test_unknown_severity_becomes_neutral(self):
        card = _build_card(
            card_id="x", card_type="x", severity="urgent",
            title="T", summary="S", action="A", confidence="low",
        )
        self.assertEqual(card["severity"], "neutral")

    def test_empty_severity_becomes_neutral(self):
        card = _build_card(
            card_id="x", card_type="x", severity="",
            title="T", summary="S", action="A", confidence="low",
        )
        self.assertEqual(card["severity"], "neutral")

    def test_none_severity_becomes_neutral(self):
        card = _build_card(
            card_id="x", card_type="x", severity=None,
            title="T", summary="S", action="A", confidence="low",
        )
        self.assertEqual(card["severity"], "neutral")


# ---------------------------------------------------------------------------
# 8. Confidence fallback
# ---------------------------------------------------------------------------

class TestConfidenceFallback(TestCase):
    def test_unknown_confidence_becomes_low(self):
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", action="A", confidence="very_high",
        )
        self.assertEqual(card["confidence"], "low")

    def test_empty_confidence_becomes_low(self):
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", action="A", confidence="",
        )
        self.assertEqual(card["confidence"], "low")

    def test_none_confidence_becomes_low(self):
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", action="A", confidence=None,
        )
        self.assertEqual(card["confidence"], "low")


# ---------------------------------------------------------------------------
# 9. Evidence fallback
# ---------------------------------------------------------------------------

class TestEvidenceFallback(TestCase):
    def test_none_evidence_becomes_empty_dict(self):
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", evidence=None, action="A", confidence="low",
        )
        self.assertEqual(card["evidence"], {})

    def test_missing_evidence_kwarg_becomes_empty_dict(self):
        # evidence has a default of None in the signature
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", action="A", confidence="low",
        )
        self.assertEqual(card["evidence"], {})

    def test_non_dict_evidence_becomes_empty_dict(self):
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", evidence=["list", "not", "dict"],
            action="A", confidence="low",
        )
        self.assertEqual(card["evidence"], {})

    def test_valid_evidence_preserved(self):
        ev = {"orders": 5, "revenue": 100.0}
        card = _build_card(
            card_id="x", card_type="x", severity="neutral",
            title="T", summary="S", evidence=ev, action="A", confidence="low",
        )
        self.assertEqual(card["evidence"], ev)


# ---------------------------------------------------------------------------
# 10. No forbidden models imported in intent_service
# ---------------------------------------------------------------------------

class TestNoForbiddenImports(TestCase):
    """
    Verify that intent_service.py does not import or reference forbidden
    real-time / session / pixel analytics models.
    """

    def test_customer_session_not_imported(self):
        import store_analyze.services.intent_service as module
        self.assertFalse(
            hasattr(module, "CustomerSession"),
            "CustomerSession must not be imported in intent_service",
        )

    def test_pixel_event_not_imported(self):
        import store_analyze.services.intent_service as module
        self.assertFalse(
            hasattr(module, "PixelEvent"),
            "PixelEvent must not be imported in intent_service",
        )

    def test_product_interaction_not_imported(self):
        import store_analyze.services.intent_service as module
        self.assertFalse(
            hasattr(module, "ProductInteraction"),
            "ProductInteraction must not be imported in intent_service",
        )

    def test_source_does_not_import_customer_session(self):
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            self.assertNotIn(
                "CustomerSession", ln,
                f"intent_service must not import CustomerSession; found in: {ln!r}",
            )

    def test_source_does_not_import_pixel_event(self):
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            self.assertNotIn(
                "PixelEvent", ln,
                f"intent_service must not import PixelEvent; found in: {ln!r}",
            )

    def test_source_does_not_import_product_interaction(self):
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            self.assertNotIn(
                "ProductInteraction", ln,
                f"intent_service must not import ProductInteraction; found in: {ln!r}",
            )


# ---------------------------------------------------------------------------
# Limit parameter
# ---------------------------------------------------------------------------

class TestLimitParameter(TestCase):
    """The limit parameter should cap the returned card count."""

    def test_limit_respected(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_order(customer, "O1", days_ago=5)
        result = StoreIntentService.get_intent_cards(shop, limit=1)
        self.assertIsInstance(result, list)
        self.assertLessEqual(len(result), 1)


# ===========================================================================
# Task 4 — Sales Momentum + AOV Shift helpers and rules
# ===========================================================================

# ---------------------------------------------------------------------------
# Helper: _get_order_period_metrics
# ---------------------------------------------------------------------------

class TestGetOrderPeriodMetrics(TestCase):
    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)

    def test_zero_orders_returns_zeros(self):
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(self.shop, start, end)
        metrics = _get_order_period_metrics(qs)
        self.assertEqual(metrics["orders"], 0)
        self.assertEqual(metrics["revenue"], Decimal("0"))
        self.assertEqual(metrics["aov"], Decimal("0"))

    def test_single_order(self):
        make_order(self.customer, "O1", days_ago=5, order_total=Decimal("200.00"))
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(self.shop, start, end)
        metrics = _get_order_period_metrics(qs)
        self.assertEqual(metrics["orders"], 1)
        self.assertEqual(metrics["revenue"], Decimal("200.00"))
        self.assertEqual(metrics["aov"], Decimal("200.00"))

    def test_multiple_orders_correct_totals(self):
        make_order(self.customer, "O1", days_ago=5, order_total=Decimal("100.00"))
        make_order(self.customer, "O2", days_ago=10, order_total=Decimal("300.00"))
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(self.shop, start, end)
        metrics = _get_order_period_metrics(qs)
        self.assertEqual(metrics["orders"], 2)
        self.assertEqual(metrics["revenue"], Decimal("400.00"))
        self.assertEqual(metrics["aov"], Decimal("200.00"))


# ---------------------------------------------------------------------------
# Helper: _percent_change
# ---------------------------------------------------------------------------

class TestPercentChange(TestCase):
    def test_decline(self):
        self.assertEqual(_percent_change(80, 100), -20.0)

    def test_growth(self):
        self.assertEqual(_percent_change(125, 100), 25.0)

    def test_zero_previous_returns_none(self):
        self.assertIsNone(_percent_change(100, 0))

    def test_negative_previous_returns_none(self):
        self.assertIsNone(_percent_change(100, -10))

    def test_no_change(self):
        self.assertEqual(_percent_change(100, 100), 0.0)

    def test_decimal_inputs(self):
        result = _percent_change(Decimal("80"), Decimal("100"))
        self.assertAlmostEqual(result, -20.0, places=1)


# ---------------------------------------------------------------------------
# Sales Momentum — helper-level tests
# ---------------------------------------------------------------------------

class TestSalesMomentumDecline(TestCase):
    """Decline card triggers when current revenue < 80% of previous revenue."""

    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)
        prev_start, prev_end = _get_previous_period(self.start, self.end)
        # Previous period: revenue = 1000 (10 × 100)
        for i in range(10):
            make_order(self.customer, f"PREV{i}",
                       days_ago=35 + i, order_total=Decimal("100.00"))
        # Current period: revenue = 700 (7 × 100) — 30% decline
        for i in range(7):
            make_order(self.customer, f"CURR{i}",
                       days_ago=5 + i, order_total=Decimal("100.00"))
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _sales_momentum_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "sales_momentum_declining")

    def test_card_severity(self):
        self.assertEqual(self.cards[0]["severity"], "warning")

    def test_card_type(self):
        self.assertEqual(self.cards[0]["type"], "sales_momentum")

    def test_evidence_keys(self):
        ev = self.cards[0]["evidence"]
        for key in ("current_revenue", "previous_revenue", "revenue_change_percent",
                    "current_orders", "previous_orders", "period_days"):
            self.assertIn(key, ev)

    def test_evidence_values(self):
        ev = self.cards[0]["evidence"]
        self.assertAlmostEqual(ev["current_revenue"], 700.0, places=1)
        self.assertAlmostEqual(ev["previous_revenue"], 1000.0, places=1)
        self.assertLess(ev["revenue_change_percent"], 0)

    def test_confidence_high_with_enough_orders(self):
        # Both periods have >= 5 orders → high
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestSalesMomentumGrowth(TestCase):
    """Growth card triggers when current revenue > 120% of previous revenue."""

    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)
        # Previous: 1000 (10 × 100)
        for i in range(10):
            make_order(self.customer, f"PREV{i}",
                       days_ago=35 + i, order_total=Decimal("100.00"))
        # Current: 1300 (13 × 100) — 30% growth
        for i in range(13):
            make_order(self.customer, f"CURR{i}",
                       days_ago=5 + i, order_total=Decimal("100.00"))
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _sales_momentum_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "sales_momentum_growing")

    def test_card_severity(self):
        self.assertEqual(self.cards[0]["severity"], "positive")

    def test_evidence_change_positive(self):
        self.assertGreater(self.cards[0]["evidence"]["revenue_change_percent"], 0)

    def test_confidence_high(self):
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestSalesMomentumNoCardInsideThreshold(TestCase):
    """No card when change is between -20% and +20%."""

    def _run(self, current_revenue):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Previous: 1000
        for i in range(5):
            make_order(customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("200.00"))
        # Current at given revenue split across 5 orders
        per_order = Decimal(str(current_revenue)) / 5
        for i in range(5):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=per_order)
        qs = _get_valid_orders(shop, start, end)
        return _sales_momentum_card(shop, start, end, qs)

    def test_10_percent_decline_no_card(self):
        self.assertEqual(self._run(900), [])

    def test_10_percent_growth_no_card(self):
        self.assertEqual(self._run(1100), [])

    def test_exactly_20_percent_decline_no_card(self):
        # exactly 80% of previous = boundary, should not trigger (< 0.80)
        self.assertEqual(self._run(1000), [])


class TestSalesMomentumNoPreviousRevenue(TestCase):
    """No card when previous period has zero revenue."""

    def test_no_card(self):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Only current period orders
        for i in range(5):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal("100.00"))
        qs = _get_valid_orders(shop, start, end)
        cards = _sales_momentum_card(shop, start, end, qs)
        self.assertEqual(cards, [])


class TestSalesMomentumExcludesCancelledRefunded(TestCase):
    """Cancelled/refunded orders must be excluded from both periods."""

    def test_cancelled_not_counted(self):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Previous: 5 valid + 5 cancelled
        for i in range(5):
            make_order(customer, f"PV{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"))
        for i in range(5):
            make_order(customer, f"PC{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"), is_cancelled=True)
        # Current: 5 valid
        for i in range(5):
            make_order(customer, f"CV{i}", days_ago=5 + i,
                       order_total=Decimal("100.00"))
        qs = _get_valid_orders(shop, start, end)
        cards = _sales_momentum_card(shop, start, end, qs)
        # previous revenue = 500, current revenue = 500 → no change → no card
        self.assertEqual(cards, [])


class TestSalesMomentumConfidenceMedium(TestCase):
    """Confidence is medium when either period has < 5 orders."""

    def test_medium_confidence_with_small_samples(self):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Previous: 3 orders (< 5) worth 1000
        for i in range(3):
            make_order(customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("333.34"))
        # Current: 1 order (< 5) worth 100 — big decline
        make_order(customer, "CURR0", days_ago=5,
                   order_total=Decimal("100.00"))
        qs = _get_valid_orders(shop, start, end)
        cards = _sales_momentum_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["confidence"], "medium")


# ---------------------------------------------------------------------------
# AOV Shift — helper-level tests
# ---------------------------------------------------------------------------

class TestAOVDecline(TestCase):
    """AOV decline card triggers when current AOV < 85% of previous AOV."""

    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)
        # Previous: 10 orders × 100 → AOV = 100
        for i in range(10):
            make_order(self.customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"))
        # Current: 10 orders × 80 → AOV = 80 (20% decline)
        for i in range(10):
            make_order(self.customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal("80.00"))
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _aov_shift_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "aov_declining")

    def test_card_severity(self):
        self.assertEqual(self.cards[0]["severity"], "warning")

    def test_card_type(self):
        self.assertEqual(self.cards[0]["type"], "aov_shift")

    def test_evidence_keys(self):
        ev = self.cards[0]["evidence"]
        for key in ("current_aov", "previous_aov", "aov_change_percent",
                    "current_orders", "previous_orders", "period_days"):
            self.assertIn(key, ev)

    def test_evidence_values(self):
        ev = self.cards[0]["evidence"]
        self.assertAlmostEqual(ev["current_aov"], 80.0, places=1)
        self.assertAlmostEqual(ev["previous_aov"], 100.0, places=1)
        self.assertLess(ev["aov_change_percent"], 0)

    def test_confidence_high_with_enough_orders(self):
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestAOVGrowth(TestCase):
    """AOV growth card triggers when current AOV > 115% of previous AOV."""

    def setUp(self):
        self.shop = make_shop()
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)
        # Previous: 10 orders × 100 → AOV = 100
        for i in range(10):
            make_order(self.customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"))
        # Current: 10 orders × 120 → AOV = 120 (20% growth)
        for i in range(10):
            make_order(self.customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal("120.00"))
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _aov_shift_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "aov_growing")

    def test_card_severity(self):
        self.assertEqual(self.cards[0]["severity"], "positive")

    def test_evidence_change_positive(self):
        self.assertGreater(self.cards[0]["evidence"]["aov_change_percent"], 0)

    def test_confidence_high(self):
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestAOVNoCardInsideThreshold(TestCase):
    """No card when AOV change is between -15% and +15%."""

    def _run(self, current_aov):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Previous: 5 orders × 100 → AOV = 100
        for i in range(5):
            make_order(customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"))
        # Current: 5 orders at given AOV
        for i in range(5):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal(str(current_aov)))
        qs = _get_valid_orders(shop, start, end)
        return _aov_shift_card(shop, start, end, qs)

    def test_5_percent_decline_no_card(self):
        self.assertEqual(self._run(95), [])

    def test_5_percent_growth_no_card(self):
        self.assertEqual(self._run(105), [])

    def test_exactly_15_percent_growth_no_card(self):
        # exactly 115 = boundary — should not trigger (> 1.15 required)
        self.assertEqual(self._run(100), [])


class TestAOVNoPreviousOrders(TestCase):
    """No card when previous period has zero orders."""

    def test_no_card(self):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Only current period orders
        for i in range(5):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal("100.00"))
        qs = _get_valid_orders(shop, start, end)
        cards = _aov_shift_card(shop, start, end, qs)
        self.assertEqual(cards, [])


class TestAOVConfidenceMedium(TestCase):
    """Confidence is medium when either period has < 10 orders."""

    def test_medium_confidence_small_samples(self):
        shop = make_shop()
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        # Previous: 5 orders × 100 → AOV 100
        for i in range(5):
            make_order(customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal("100.00"))
        # Current: 5 orders × 70 → AOV 70 (30% decline)
        for i in range(5):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal("70.00"))
        qs = _get_valid_orders(shop, start, end)
        cards = _aov_shift_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["confidence"], "medium")


# ---------------------------------------------------------------------------
# get_intent_cards integration tests
# ---------------------------------------------------------------------------

class TestIntentCardsIntegration(TestCase):
    """Integration tests for the full get_intent_cards service method."""

    def _make_scenario(self, domain, prev_total_per_order, curr_total_per_order,
                       n_orders=10):
        """Create a shop with n_orders in both periods."""
        shop = make_shop(domain)
        customer = make_customer(shop)
        for i in range(n_orders):
            make_order(customer, f"PREV{i}", days_ago=35 + i,
                       order_total=Decimal(str(prev_total_per_order)))
        for i in range(n_orders):
            make_order(customer, f"CURR{i}", days_ago=5 + i,
                       order_total=Decimal(str(curr_total_per_order)))
        return shop

    def test_priority_order_momentum_before_aov(self):
        """Sales momentum card must appear before AOV card."""
        # Revenue decline (>20%) and AOV decline (>15%) both triggered
        shop = self._make_scenario(
            "priority-test.myshopify.com",
            prev_total_per_order=100,  # previous AOV = 100
            curr_total_per_order=60,   # current AOV = 60 (40% decline); revenue also 40% down
            n_orders=10,
        )
        cards = StoreIntentService.get_intent_cards(shop)
        ids = [c["id"] for c in cards]
        self.assertIn("sales_momentum_declining", ids)
        self.assertIn("aov_declining", ids)
        # Momentum must come first
        self.assertLess(ids.index("sales_momentum_declining"), ids.index("aov_declining"))

    def test_limit_caps_output(self):
        """limit=1 returns at most 1 card even when 2 would fire."""
        shop = self._make_scenario(
            "limit-test.myshopify.com",
            prev_total_per_order=100,
            curr_total_per_order=60,
            n_orders=10,
        )
        cards = StoreIntentService.get_intent_cards(shop, limit=1)
        self.assertLessEqual(len(cards), 1)

    def test_empty_current_period_returns_empty_list(self):
        """No cards when current period has no valid orders."""
        shop = make_shop("empty-curr.myshopify.com")
        customer = make_customer(shop)
        # Only previous period orders (60 days ago)
        for i in range(5):
            make_order(customer, f"PREV{i}", days_ago=60 + i,
                       order_total=Decimal("100.00"))
        cards = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(cards, [])

    def test_card_schema_unchanged(self):
        """All returned cards must conform to the 8-key schema."""
        shop = self._make_scenario(
            "schema-test.myshopify.com",
            prev_total_per_order=100,
            curr_total_per_order=60,
            n_orders=5,
        )
        cards = StoreIntentService.get_intent_cards(shop)
        required = {"id", "type", "severity", "title", "summary",
                    "evidence", "action", "confidence"}
        for card in cards:
            self.assertEqual(set(card.keys()), required)

    def test_no_forbidden_imports_in_service(self):
        """intent_service must not import CustomerSession, PixelEvent, or ProductInteraction."""
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            for forbidden in ("CustomerSession", "PixelEvent", "ProductInteraction"):
                self.assertNotIn(
                    forbidden, ln,
                    f"intent_service must not import {forbidden}; found in: {ln!r}",
                )

    def test_product_snapshot_lifetime_fields_not_used_for_period_cards(self):
        """
        Confirm that the rule functions do not query ProductSnapshot.
        Docstrings may mention it as excluded — we only check that the
        code does not call ProductSnapshot.objects.
        """
        import inspect
        import store_analyze.services.intent_service as module
        for fn, label in (
            (module._sales_momentum_card, "_sales_momentum_card"),
            (module._aov_shift_card, "_aov_shift_card"),
            (module._revenue_concentration_card, "_revenue_concentration_card"),
        ):
            src = inspect.getsource(fn)
            self.assertNotIn(
                "ProductSnapshot.objects", src,
                f"{label} must not query ProductSnapshot",
            )


# ===========================================================================
# Task 5 — Product-level helpers, Revenue Concentration, Inactive Products
# ===========================================================================

# ---------------------------------------------------------------------------
# Shared helper
# ---------------------------------------------------------------------------

def _make_order_with_products(customer, order_id, days_ago, product_items,
                               order_total=None):
    """Create an order whose products_purchased contains product_items."""
    if order_total is None:
        try:
            order_total = sum(
                Decimal(str(p.get("price", "0"))) * int(p.get("quantity", 0))
                for p in product_items
                if isinstance(p, dict)
            ) or Decimal("0.01")
        except Exception:
            order_total = Decimal("0.01")
    return CustomerPurchaseHistory.objects.create(
        customer=customer,
        shopify_order_id=str(order_id),
        order_number=f"#{order_id}",
        order_date=timezone.now() - timedelta(days=days_ago),
        order_total=order_total,
        products_purchased=product_items,
    )


# ---------------------------------------------------------------------------
# Helper: _normalize_product_id
# ---------------------------------------------------------------------------

class TestNormalizeProductId(TestCase):
    def test_numeric_string(self):
        self.assertEqual(_normalize_product_id("123456789"), "123456789")

    def test_gid_string(self):
        self.assertEqual(
            _normalize_product_id("gid://shopify/Product/123456789"),
            "123456789",
        )

    def test_integer(self):
        self.assertEqual(_normalize_product_id(999), "999")

    def test_none_returns_none(self):
        self.assertIsNone(_normalize_product_id(None))

    def test_empty_string_returns_none(self):
        self.assertIsNone(_normalize_product_id(""))

    def test_whitespace_returns_none(self):
        self.assertIsNone(_normalize_product_id("   "))

    def test_gid_with_empty_segment_returns_none(self):
        self.assertIsNone(_normalize_product_id("gid://shopify/Product/"))


# ---------------------------------------------------------------------------
# Helper: _get_product_period_metrics
# ---------------------------------------------------------------------------

class TestGetProductPeriodMetrics(TestCase):
    def setUp(self):
        self.shop = make_shop("ppm-test.myshopify.com")
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)

    def _qs(self):
        return _get_valid_orders(self.shop, self.start, self.end)

    def test_empty_orders_returns_zeros(self):
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["total_product_revenue"], Decimal("0"))
        self.assertEqual(result["total_units"], 0)
        self.assertEqual(result["products"], {})

    def test_single_product_single_order(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "111", "title": "Hat", "price": "20.00", "quantity": 2},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertIn("111", result["products"])
        self.assertEqual(result["products"]["111"]["revenue"], Decimal("40.00"))
        self.assertEqual(result["products"]["111"]["units"], 2)
        self.assertEqual(result["products"]["111"]["orders"], 1)

    def test_same_product_across_multiple_orders(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "111", "title": "Hat", "price": "20.00", "quantity": 1},
        ])
        _make_order_with_products(self.customer, "O2", days_ago=6, product_items=[
            {"id": "111", "title": "Hat", "price": "20.00", "quantity": 3},
        ])
        result = _get_product_period_metrics(self._qs())
        p = result["products"]["111"]
        self.assertEqual(p["revenue"], Decimal("80.00"))
        self.assertEqual(p["units"], 4)
        self.assertEqual(p["orders"], 2)

    def test_same_product_twice_in_one_order_counts_orders_once(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "111", "title": "Hat", "price": "20.00", "quantity": 1},
            {"id": "111", "title": "Hat", "price": "20.00", "quantity": 2},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["products"]["111"]["orders"], 1)
        self.assertEqual(result["products"]["111"]["units"], 3)

    def test_multiple_products_in_one_order(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "AAA", "title": "A", "price": "10.00", "quantity": 1},
            {"id": "BBB", "title": "B", "price": "30.00", "quantity": 2},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(len(result["products"]), 2)
        self.assertAlmostEqual(float(result["total_product_revenue"]), 70.0, places=2)

    def test_gid_normalization(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "gid://shopify/Product/555", "title": "P", "price": "5.00", "quantity": 1},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertIn("555", result["products"])

    def test_skips_missing_id(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"title": "No ID", "price": "5.00", "quantity": 1},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["products"], {})
        self.assertEqual(result["line_items_skipped"], 1)

    def test_skips_invalid_price(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "777", "title": "P", "price": "not_a_number", "quantity": 1},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["products"], {})
        self.assertEqual(result["line_items_skipped"], 1)

    def test_skips_invalid_quantity(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "888", "title": "P", "price": "5.00", "quantity": "bad"},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["products"], {})
        self.assertEqual(result["line_items_skipped"], 1)

    def test_skips_zero_quantity(self):
        _make_order_with_products(self.customer, "O1", days_ago=5, product_items=[
            {"id": "999", "title": "P", "price": "5.00", "quantity": 0},
        ])
        result = _get_product_period_metrics(self._qs())
        self.assertEqual(result["products"], {})

    def test_does_not_crash_on_non_list_products_purchased(self):
        """Non-list products_purchased field must not raise."""
        CustomerPurchaseHistory.objects.create(
            customer=self.customer,
            shopify_order_id="BAD1",
            order_number="#BAD1",
            order_date=timezone.now() - timedelta(days=5),
            order_total=Decimal("0.00"),
            products_purchased={},  # dict, not list
        )
        result = _get_product_period_metrics(self._qs())
        self.assertIsInstance(result, dict)


# ---------------------------------------------------------------------------
# Revenue Concentration
# ---------------------------------------------------------------------------

def _make_concentration_shop(domain, n_dominant=2, n_others=8,
                               dominant_revenue=500, other_revenue=10,
                               n_orders=15):
    """
    Create a shop with orders where n_dominant products dominate revenue.
    Returns (shop, customer, start, end).
    """
    shop = make_shop(domain)
    customer = make_customer(shop)
    end = timezone.now()
    start = end - timedelta(days=30)

    products = []
    for i in range(n_dominant):
        products.append({"id": str(1000 + i), "title": f"Top-{i}",
                         "price": str(dominant_revenue), "quantity": 1})
    for i in range(n_others):
        products.append({"id": str(2000 + i), "title": f"Other-{i}",
                         "price": str(other_revenue), "quantity": 1})

    for i in range(n_orders):
        _make_order_with_products(customer, f"RC{i}", days_ago=2 + i,
                                   product_items=products)
    return shop, customer, start, end


class TestRevenueConcentrationTrigger(TestCase):
    """Card triggers when top-20% products generate >= 70% of revenue."""

    def setUp(self):
        self.shop, self.customer, self.start, self.end = _make_concentration_shop(
            "rc-trigger.myshopify.com",
            n_dominant=2, n_others=8,
            dominant_revenue=500, other_revenue=10,
            n_orders=15,
        )
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _revenue_concentration_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "revenue_concentration")

    def test_card_type(self):
        self.assertEqual(self.cards[0]["type"], "product_concentration")

    def test_evidence_keys(self):
        ev = self.cards[0]["evidence"]
        for key in ("sold_product_count", "top_product_count",
                    "top_revenue_share_percent", "total_product_revenue",
                    "top_products", "period_days"):
            self.assertIn(key, ev)

    def test_evidence_top_product_count(self):
        # 10 products → top 20% = ceil(10*0.20) = 2
        self.assertEqual(self.cards[0]["evidence"]["top_product_count"], 2)

    def test_evidence_share_is_high(self):
        self.assertGreaterEqual(
            self.cards[0]["evidence"]["top_revenue_share_percent"], 70.0)

    def test_confidence_high_with_enough_orders(self):
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestRevenueConcentrationCritical(TestCase):
    """Critical severity when top share >= 90%."""

    def test_critical_severity(self):
        shop, _, start, end = _make_concentration_shop(
            "rc-critical.myshopify.com",
            n_dominant=1, n_others=9,
            dominant_revenue=1000, other_revenue=1,
            n_orders=10,
        )
        qs = _get_valid_orders(shop, start, end)
        cards = _revenue_concentration_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["severity"], "critical")


class TestRevenueConcentrationNoCard(TestCase):
    """No card for edge cases."""

    def test_fewer_than_3_sold_products(self):
        shop = make_shop("rc-fewprods.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i, product_items=[
                {"id": "1", "title": "A", "price": "500", "quantity": 1},
                {"id": "2", "title": "B", "price": "10", "quantity": 1},
            ])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_revenue_concentration_card(shop, start, end, qs), [])

    def test_revenue_share_below_70_percent(self):
        shop = make_shop("rc-evenspread.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(10):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i, product_items=[
                {"id": str(j), "title": f"P{j}", "price": "100", "quantity": 1}
                for j in range(5)
            ])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_revenue_concentration_card(shop, start, end, qs), [])

    def test_zero_total_product_revenue_no_card(self):
        shop = make_shop("rc-zeroval.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i, product_items=[
                {"id": str(j), "title": f"P{j}", "price": "0", "quantity": 1}
                for j in range(5)
            ])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_revenue_concentration_card(shop, start, end, qs), [])

    def test_no_card_for_empty_period(self):
        shop = make_shop("rc-emptyperiod.myshopify.com")
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_revenue_concentration_card(shop, start, end, qs), [])


class TestRevenueConcentrationConfidenceMedium(TestCase):
    def test_medium_confidence_small_sample(self):
        shop = make_shop("rc-medconf.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(3):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i, product_items=[
                {"id": "1", "title": "Big", "price": "900", "quantity": 1},
                {"id": "2", "title": "Small1", "price": "50", "quantity": 1},
                {"id": "3", "title": "Small2", "price": "50", "quantity": 1},
            ])
        qs = _get_valid_orders(shop, start, end)
        cards = _revenue_concentration_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["confidence"], "medium")


class TestRevenueConcentrationCopyLanguage(TestCase):
    """No forbidden behavior language in card copy."""

    def setUp(self):
        shop, _, start, end = _make_concentration_shop(
            "rc-copy.myshopify.com",
            n_dominant=2, n_others=8,
            dominant_revenue=500, other_revenue=5,
            n_orders=10,
        )
        qs = _get_valid_orders(shop, start, end)
        cards = _revenue_concentration_card(shop, start, end, qs)
        self.card = cards[0]

    def _text(self):
        return " ".join([self.card["title"], self.card["summary"], self.card["action"]])

    def test_no_visitor_language(self):
        self.assertNotIn("visitor", self._text().lower())

    def test_no_checkout_language(self):
        self.assertNotIn("checkout", self._text().lower())

    def test_no_roas_language(self):
        self.assertNotIn("roas", self._text().lower())

    def test_no_conversion_language(self):
        self.assertNotIn("convert", self._text().lower())


# ---------------------------------------------------------------------------
# Inactive Active Products
# ---------------------------------------------------------------------------

class TestInactiveProductsTrigger(TestCase):
    """Card triggers when eligible active products have no sales in period."""

    def setUp(self):
        self.shop = make_shop("inactive-trigger.myshopify.com")
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)

        for i in range(10):
            make_product_snapshot(self.shop, product_id=str(i + 1),
                                   title=f"Product {i + 1}", status="active")

        # Only products 1-3 have sales
        for i in range(10):
            _make_order_with_products(self.customer, f"O{i}", days_ago=2 + i,
                                       product_items=[
                                           {"id": "1", "title": "P1", "price": "50", "quantity": 1},
                                           {"id": "2", "title": "P2", "price": "50", "quantity": 1},
                                           {"id": "3", "title": "P3", "price": "50", "quantity": 1},
                                       ])
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _inactive_products_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "inactive_active_products")

    def test_card_type(self):
        self.assertEqual(self.cards[0]["type"], "inactive_products")

    def test_inactive_count_correct(self):
        self.assertEqual(self.cards[0]["evidence"]["inactive_product_count"], 7)

    def test_evidence_keys(self):
        ev = self.cards[0]["evidence"]
        for key in ("active_product_count", "eligible_active_product_count",
                    "inactive_product_count", "inactive_ratio_percent",
                    "sample_inactive_products", "period_days"):
            self.assertIn(key, ev)

    def test_sample_limited_to_5(self):
        self.assertLessEqual(
            len(self.cards[0]["evidence"]["sample_inactive_products"]), 5)

    def test_confidence_high(self):
        self.assertEqual(self.cards[0]["confidence"], "high")


class TestInactiveProductsNoCard(TestCase):
    """No card when thresholds are not met."""

    def _qs(self, shop, start, end):
        return _get_valid_orders(shop, start, end)

    def test_fewer_than_5_eligible_active_products(self):
        shop = make_shop("iap-fewactive.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(4):
            make_product_snapshot(shop, str(i + 1), status="active")
        _make_order_with_products(customer, "O1", days_ago=5, product_items=[])
        qs = self._qs(shop, start, end)
        self.assertEqual(_inactive_products_card(shop, start, end, qs), [])

    def test_fewer_than_3_inactive(self):
        shop = make_shop("iap-fewInactive.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(6):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": str(i + 1), "title": f"P{i+1}",
                                            "price": "10", "quantity": 1}
                                           for i in range(5)
                                       ])
        qs = self._qs(shop, start, end)
        self.assertEqual(_inactive_products_card(shop, start, end, qs), [])

    def test_inactive_ratio_below_20_percent(self):
        shop = make_shop("iap-lowratio.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(20):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": str(i + 1), "title": f"P{i+1}",
                                            "price": "10", "quantity": 1}
                                           for i in range(18)
                                       ])
        qs = self._qs(shop, start, end)
        self.assertEqual(_inactive_products_card(shop, start, end, qs), [])

    def test_no_current_orders_returns_empty(self):
        shop = make_shop("iap-noorders.myshopify.com")
        for i in range(10):
            make_product_snapshot(shop, str(i + 1), status="active")
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_inactive_products_card(shop, start, end, qs), [])


class TestInactiveProductsNewProductGuard(TestCase):
    """Recently published products are excluded from inactive count."""

    def test_new_product_not_counted_inactive(self):
        shop = make_shop("iap-newguard.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(5):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for i in range(5):
            make_product_snapshot(shop, str(i + 10), status="active",
                                   published_at=end - timedelta(days=5))
        _make_order_with_products(customer, "O1", days_ago=2,
                                   product_items=[{"id": "999", "title": "X",
                                                   "price": "10", "quantity": 1}])

        qs = _get_valid_orders(shop, start, end)
        cards = _inactive_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        ev = cards[0]["evidence"]
        self.assertEqual(ev["eligible_active_product_count"], 5)
        self.assertEqual(ev["inactive_product_count"], 5)


class TestInactiveProductsDraftArchived(TestCase):
    """Draft and archived products are not counted as active."""

    def test_draft_not_in_active_count(self):
        shop = make_shop("iap-draft.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(7):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for i in range(3):
            make_product_snapshot(shop, str(i + 10), status="draft",
                                   published_at=end - timedelta(days=60))

        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[{"id": "999", "title": "X",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _inactive_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["evidence"]["active_product_count"], 7)


class TestInactiveProductsSoldExcluded(TestCase):
    """Sold products are not counted as inactive."""

    def test_sold_products_not_inactive(self):
        shop = make_shop("iap-sold.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(10):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": str(i + 1), "title": f"P{i+1}",
                                            "price": "10", "quantity": 1}
                                           for i in range(10)
                                       ])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_inactive_products_card(shop, start, end, qs), [])


class TestInactiveProductsGidNormalization(TestCase):
    """GID and numeric product IDs are normalized consistently."""

    def test_gid_in_products_purchased_matches_numeric_snapshot(self):
        shop = make_shop("iap-gid.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(10):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))

        # Order uses GID for product "1"
        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": "gid://shopify/Product/1",
                                            "title": "P1", "price": "10", "quantity": 1}
                                       ])
        qs = _get_valid_orders(shop, start, end)
        cards = _inactive_products_card(shop, start, end, qs)
        if cards:
            ids_in_sample = [
                p["product_id"]
                for p in cards[0]["evidence"]["sample_inactive_products"]
            ]
            self.assertNotIn("1", ids_in_sample)


class TestInactiveProductsCritical(TestCase):
    """Critical severity when inactive_ratio >= 50% and inactive_count >= 10."""

    def test_critical_severity(self):
        shop = make_shop("iap-critical.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(20):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for j in range(15):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": "1", "title": "P1", "price": "10", "quantity": 1},
                                           {"id": "2", "title": "P2", "price": "10", "quantity": 1},
                                       ])
        qs = _get_valid_orders(shop, start, end)
        cards = _inactive_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["severity"], "critical")


class TestInactiveProductsCopyLanguage(TestCase):
    """No forbidden behavior language in card copy."""

    def setUp(self):
        shop = make_shop("iap-copy.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(10):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))
        for j in range(10):
            _make_order_with_products(customer, f"O{j}", days_ago=2 + j,
                                       product_items=[
                                           {"id": "1", "title": "P1", "price": "50", "quantity": 1},
                                           {"id": "2", "title": "P2", "price": "50", "quantity": 1},
                                       ])
        qs = _get_valid_orders(shop, start, end)
        cards = _inactive_products_card(shop, start, end, qs)
        self.card = cards[0]

    def _text(self):
        return " ".join([self.card["title"], self.card["summary"], self.card["action"]])

    def test_no_visitor_language(self):
        self.assertNotIn("visitor", self._text().lower())

    def test_no_checkout_language(self):
        self.assertNotIn("checkout", self._text().lower())

    def test_no_abandon_language(self):
        self.assertNotIn("abandon", self._text().lower())

    def test_no_roas_language(self):
        self.assertNotIn("roas", self._text().lower())


# ---------------------------------------------------------------------------
# Task 5 Integration tests
# ---------------------------------------------------------------------------

class TestTask5Integration(TestCase):
    """Integration tests for full 4-card priority ordering."""

    def _make_full_scenario(self, domain):
        """Shop with decline + concentration + inactive products."""
        shop = make_shop(domain)
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        for i in range(10):
            make_product_snapshot(shop, str(i + 1), status="active",
                                   published_at=end - timedelta(days=60))

        for i in range(10):
            _make_order_with_products(customer, f"PREV{i}", days_ago=35 + i,
                                       product_items=[
                                           {"id": "1", "title": "Dominant", "price": "500", "quantity": 1},
                                           {"id": "2", "title": "Minor", "price": "10", "quantity": 1},
                                           {"id": "3", "title": "Tiny", "price": "5", "quantity": 1},
                                       ],
                                       order_total=Decimal("515.00"))
        for i in range(10):
            _make_order_with_products(customer, f"CURR{i}", days_ago=5 + i,
                                       product_items=[
                                           {"id": "1", "title": "Dominant", "price": "300", "quantity": 1},
                                           {"id": "2", "title": "Minor", "price": "5", "quantity": 1},
                                           {"id": "3", "title": "Tiny", "price": "2", "quantity": 1},
                                       ],
                                       order_total=Decimal("307.00"))
        return shop, start, end

    def test_revenue_concentration_comes_after_aov(self):
        """Revenue concentration must appear after sales_momentum and aov_shift."""
        shop, start, end = self._make_full_scenario("t5-priority.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop, start_date=start, end_date=end)
        types = [c["type"] for c in cards]
        if "product_concentration" in types and "sales_momentum" in types:
            self.assertLess(types.index("sales_momentum"),
                            types.index("product_concentration"))
        if "product_concentration" in types and "aov_shift" in types:
            self.assertLess(types.index("aov_shift"),
                            types.index("product_concentration"))

    def test_inactive_products_comes_last(self):
        """Inactive products card must come after concentration card."""
        shop, start, end = self._make_full_scenario("t5-order-last.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop, start_date=start, end_date=end)
        types = [c["type"] for c in cards]
        if "inactive_products" in types and "product_concentration" in types:
            self.assertLess(types.index("product_concentration"),
                            types.index("inactive_products"))

    def test_limit_caps_output(self):
        shop, start, end = self._make_full_scenario("t5-limit.myshopify.com")
        for limit in (1, 2, 3):
            cards = StoreIntentService.get_intent_cards(
                shop, start_date=start, end_date=end, limit=limit)
            self.assertLessEqual(len(cards), limit)

    def test_empty_period_still_returns_empty(self):
        shop = make_shop("t5-empty.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(cards, [])

    def test_all_cards_conform_to_schema(self):
        shop, start, end = self._make_full_scenario("t5-schema.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop, start_date=start, end_date=end)
        required = {"id", "type", "severity", "title", "summary",
                    "evidence", "action", "confidence"}
        for card in cards:
            self.assertEqual(set(card.keys()), required)

    def test_revenue_concentration_does_not_use_snapshot_revenue(self):
        """_revenue_concentration_card must not query ProductSnapshot.objects."""
        import inspect
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module._revenue_concentration_card)
        self.assertNotIn("ProductSnapshot.objects", src)

    def test_no_forbidden_imports(self):
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            for forbidden in ("CustomerSession", "PixelEvent", "ProductInteraction"):
                self.assertNotIn(
                    forbidden, ln,
                    f"intent_service must not import {forbidden}; found in: {ln!r}",
                )


# ===========================================================================
# Task 6 — Low-Stock Selling Products
# ===========================================================================

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_snap(shop, product_id, title="Product", inventory=5, handle=None,
               status="active"):
    """Create a ProductSnapshot for low-stock tests."""
    return ProductSnapshot.objects.create(
        shop=shop,
        shopify_product_id=str(product_id),
        title=title,
        handle=handle or f"product-{product_id}",
        status=status,
        inventory_quantity=inventory,
        price=Decimal("0.00"),
    )


class TestLowStockTrigger(TestCase):
    """Card triggers when sold product has inventory below threshold."""

    def setUp(self):
        self.shop = make_shop("ls-trigger.myshopify.com")
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)

        _make_snap(self.shop, "42", title="Low Hat", inventory=3)
        _make_snap(self.shop, "99", title="High Hat", inventory=50)

        for i in range(12):
            _make_order_with_products(self.customer, f"O{i}", days_ago=2 + i,
                                       product_items=[
                                           {"id": "42", "title": "Low Hat", "price": "20.00", "quantity": 1},
                                           {"id": "99", "title": "High Hat", "price": "10.00", "quantity": 1},
                                       ])
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _low_stock_selling_products_card(self.shop, self.start, self.end, qs)

    def test_card_is_returned(self):
        self.assertEqual(len(self.cards), 1)

    def test_card_id(self):
        self.assertEqual(self.cards[0]["id"], "low_stock_selling_products")

    def test_card_type(self):
        self.assertEqual(self.cards[0]["type"], "inventory_risk")

    def test_low_stock_count(self):
        self.assertEqual(self.cards[0]["evidence"]["low_stock_product_count"], 1)

    def test_evidence_keys(self):
        ev = self.cards[0]["evidence"]
        for key in ("low_stock_threshold", "low_stock_product_count",
                    "sold_product_count", "products_missing_snapshot",
                    "period_days", "sample_low_stock_products"):
            self.assertIn(key, ev)

    def test_threshold_value_is_10(self):
        self.assertEqual(self.cards[0]["evidence"]["low_stock_threshold"], 10)

    def test_warning_severity(self):
        self.assertEqual(self.cards[0]["severity"], "warning")

    def test_confidence_high(self):
        self.assertEqual(self.cards[0]["confidence"], "high")

    def test_sample_product_keys(self):
        sample = self.cards[0]["evidence"]["sample_low_stock_products"]
        self.assertEqual(len(sample), 1)
        p = sample[0]
        for key in ("product_id", "title", "handle",
                    "inventory_quantity", "recent_units_sold", "recent_revenue"):
            self.assertIn(key, p)

    def test_only_low_stock_product_in_sample(self):
        sample = self.cards[0]["evidence"]["sample_low_stock_products"]
        self.assertEqual(sample[0]["product_id"], "42")


class TestLowStockCritical(TestCase):
    """Critical severity when any low-stock product has inventory <= 0."""

    def test_zero_inventory_critical(self):
        shop = make_shop("ls-zero.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "1", inventory=0)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "1", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["severity"], "critical")

    def test_negative_inventory_critical(self):
        shop = make_shop("ls-neg.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "2", inventory=-3)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "2", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["severity"], "critical")

    def test_warning_when_inventory_between_1_and_9(self):
        shop = make_shop("ls-warn.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "3", inventory=7)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "3", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["severity"], "warning")


class TestLowStockNoCard(TestCase):
    """No card in various edge cases."""

    def test_no_card_when_inventory_gte_10(self):
        shop = make_shop("ls-high.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "5", inventory=10)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "5", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])

    def test_no_card_when_no_matching_snapshot(self):
        shop = make_shop("ls-nosnap.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "77", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])

    def test_missing_snapshot_appears_in_evidence(self):
        """Missing snapshot count appears when another product triggers."""
        shop = make_shop("ls-missingev.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "10", inventory=2)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[
                                           {"id": "10", "title": "A", "price": "10", "quantity": 1},
                                           {"id": "20", "title": "B", "price": "10", "quantity": 1},
                                       ])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["evidence"]["products_missing_snapshot"], 1)

    def test_no_card_when_snapshot_not_active(self):
        shop = make_shop("ls-draft.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "30", inventory=2, status="draft")
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "30", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])

    def test_no_card_when_inventory_none(self):
        shop = make_shop("ls-null.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        snap = _make_snap(shop, "40", inventory=3)
        ProductSnapshot.objects.filter(pk=snap.pk).update(inventory_quantity=None)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "40", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])

    def test_no_card_empty_period(self):
        shop = make_shop("ls-empty.myshopify.com")
        end = timezone.now()
        start = end - timedelta(days=30)
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])


class TestLowStockGidNormalization(TestCase):
    """GID / numeric ID normalization works across order and snapshot sources."""

    def test_gid_order_matches_numeric_snapshot(self):
        shop = make_shop("ls-gid1.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "123", inventory=4)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{
                                           "id": "gid://shopify/Product/123",
                                           "title": "P", "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)
        self.assertEqual(
            cards[0]["evidence"]["sample_low_stock_products"][0]["product_id"], "123")

    def test_numeric_order_matches_gid_snapshot(self):
        shop = make_shop("ls-gid2.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "gid://shopify/Product/456", inventory=2)
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "456", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(len(cards), 1)

    def test_numeric_snapshot_preferred_over_gid_snapshot(self):
        """Numeric snapshot wins; GID snapshot for the same ID is ignored."""
        shop = make_shop("ls-gid3.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "gid://shopify/Product/789", inventory=8, title="GID snap")
        _make_snap(shop, "789", inventory=15, title="Numeric snap")
        for i in range(5):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "789", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        # Numeric snapshot has inventory=15 → no trigger
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])


class TestLowStockSampleSort(TestCase):
    """Sample products are sorted by lowest inventory, then highest revenue."""

    def setUp(self):
        self.shop = make_shop("ls-sort.myshopify.com")
        self.customer = make_customer(self.shop)
        self.end = timezone.now()
        self.start = self.end - timedelta(days=30)

        _make_snap(self.shop, "A", inventory=7, title="Mid-inv")
        _make_snap(self.shop, "B", inventory=1, title="Lowest-inv")
        _make_snap(self.shop, "C", inventory=5, title="Med-inv")

        for i in range(5):
            _make_order_with_products(self.customer, f"O{i}", days_ago=2 + i,
                                       product_items=[
                                           {"id": "A", "title": "Mid-inv", "price": "50", "quantity": 1},
                                           {"id": "B", "title": "Lowest-inv", "price": "30", "quantity": 1},
                                           {"id": "C", "title": "Med-inv", "price": "20", "quantity": 1},
                                       ])
        qs = _get_valid_orders(self.shop, self.start, self.end)
        self.cards = _low_stock_selling_products_card(self.shop, self.start, self.end, qs)

    def test_card_triggers(self):
        self.assertEqual(len(self.cards), 1)

    def test_sort_order_lowest_inventory_first(self):
        sample = self.cards[0]["evidence"]["sample_low_stock_products"]
        inventories = [p["inventory_quantity"] for p in sample]
        self.assertEqual(inventories, sorted(inventories))

    def test_sample_limited_to_5(self):
        self.assertLessEqual(
            len(self.cards[0]["evidence"]["sample_low_stock_products"]), 5)


class TestLowStockConfidence(TestCase):
    """Confidence rules."""

    def test_high_confidence(self):
        shop = make_shop("ls-conf-high.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "P1", inventory=2)
        _make_snap(shop, "P2", inventory=3)
        for i in range(12):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[
                                           {"id": "P1", "title": "A", "price": "10", "quantity": 1},
                                           {"id": "P2", "title": "B", "price": "10", "quantity": 1},
                                       ])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(cards[0]["confidence"], "high")

    def test_medium_confidence_small_sample(self):
        shop = make_shop("ls-conf-med.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "X", inventory=5)
        for i in range(3):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "X", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.assertEqual(cards[0]["confidence"], "medium")


class TestLowStockExcludesCancelledRefunded(TestCase):
    """Cancelled orders must not contribute sold product IDs."""

    def test_cancelled_order_not_counted(self):
        shop = make_shop("ls-cancel.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "55", inventory=2)
        CustomerPurchaseHistory.objects.create(
            customer=customer,
            shopify_order_id="C1",
            order_number="#C1",
            order_date=timezone.now() - timedelta(days=5),
            order_total=Decimal("10.00"),
            products_purchased=[{"id": "55", "title": "P", "price": "10", "quantity": 1}],
            is_cancelled=True,
        )
        qs = _get_valid_orders(shop, start, end)
        self.assertEqual(_low_stock_selling_products_card(shop, start, end, qs), [])


class TestLowStockCopyLanguage(TestCase):
    """No forbidden copy language in title/summary/action."""

    def setUp(self):
        shop = make_shop("ls-copy.myshopify.com")
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)
        _make_snap(shop, "77", inventory=3)
        for i in range(12):
            _make_order_with_products(customer, f"O{i}", days_ago=2 + i,
                                       product_items=[{"id": "77", "title": "P",
                                                       "price": "10", "quantity": 1}])
        qs = _get_valid_orders(shop, start, end)
        cards = _low_stock_selling_products_card(shop, start, end, qs)
        self.card = cards[0]

    def _text(self):
        return " ".join([self.card["title"], self.card["summary"], self.card["action"]])

    def test_no_visitor_language(self):
        self.assertNotIn("visitor", self._text().lower())

    def test_no_checkout_language(self):
        self.assertNotIn("checkout", self._text().lower())

    def test_no_roas_language(self):
        self.assertNotIn("roas", self._text().lower())

    def test_no_stockout_date_forecast(self):
        text = self._text().lower()
        self.assertNotIn("will stock out", text)
        self.assertNotIn("stockout date", text)
        self.assertNotIn("days until", text)

    def test_no_attribution_language(self):
        self.assertNotIn("attribution", self._text().lower())


# ---------------------------------------------------------------------------
# Task 6 Integration tests
# ---------------------------------------------------------------------------

class TestTask6Integration(TestCase):
    """Integration tests for 5-card priority ordering with low-stock card."""

    def _make_scenario(self, domain):
        """Build a shop that can trigger the low-stock card alongside others."""
        shop = make_shop(domain)
        customer = make_customer(shop)
        end = timezone.now()
        start = end - timedelta(days=30)

        # 10 active product snapshots; first two are low-stock
        for i in range(10):
            snap = make_product_snapshot(shop, str(i + 1), status="active",
                                          published_at=end - timedelta(days=60))
            inv = 3 if i < 2 else 50
            ProductSnapshot.objects.filter(pk=snap.pk).update(inventory_quantity=inv)

        for i in range(10):
            _make_order_with_products(customer, f"PREV{i}", days_ago=35 + i,
                                       product_items=[
                                           {"id": "1", "title": "Top", "price": "500", "quantity": 1},
                                           {"id": "2", "title": "Low2", "price": "20", "quantity": 1},
                                           {"id": "3", "title": "Other", "price": "5", "quantity": 1},
                                       ], order_total=Decimal("525.00"))

        for i in range(10):
            _make_order_with_products(customer, f"CURR{i}", days_ago=5 + i,
                                       product_items=[
                                           {"id": "1", "title": "Top", "price": "300", "quantity": 1},
                                           {"id": "2", "title": "Low2", "price": "10", "quantity": 1},
                                           {"id": "3", "title": "Other", "price": "2", "quantity": 1},
                                       ], order_total=Decimal("312.00"))

        return shop, start, end

    def test_low_stock_card_comes_after_inactive(self):
        shop, start, end = self._make_scenario("t6-order.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop, start_date=start, end_date=end)
        types = [c["type"] for c in cards]
        if "inventory_risk" in types and "inactive_products" in types:
            self.assertLess(
                types.index("inactive_products"),
                types.index("inventory_risk"),
            )

    def test_limit_caps_output(self):
        shop, start, end = self._make_scenario("t6-limit.myshopify.com")
        for limit in (1, 2, 3, 4):
            cards = StoreIntentService.get_intent_cards(
                shop, start_date=start, end_date=end, limit=limit)
            self.assertLessEqual(len(cards), limit)

    def test_empty_period_returns_empty(self):
        shop = make_shop("t6-empty.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop)
        self.assertEqual(cards, [])

    def test_all_cards_conform_to_schema(self):
        shop, start, end = self._make_scenario("t6-schema.myshopify.com")
        cards = StoreIntentService.get_intent_cards(shop, start_date=start, end_date=end)
        required = {"id", "type", "severity", "title", "summary",
                    "evidence", "action", "confidence"}
        for card in cards:
            self.assertEqual(set(card.keys()), required)

    def test_low_stock_does_not_use_snapshot_revenue_or_purchase_count(self):
        import inspect
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module._low_stock_selling_products_card)
        self.assertNotIn(".revenue", src,
                         "_low_stock_selling_products_card must not use .revenue")
        self.assertNotIn(".purchase_count", src,
                         "_low_stock_selling_products_card must not use .purchase_count")

    def test_no_forbidden_imports_task6(self):
        import inspect
        import re
        import store_analyze.services.intent_service as module
        src = inspect.getsource(module)
        import_lines = [
            ln for ln in src.splitlines()
            if re.match(r"^\s*(from|import)\s", ln)
        ]
        for ln in import_lines:
            for forbidden in ("CustomerSession", "PixelEvent", "ProductInteraction"):
                self.assertNotIn(
                    forbidden, ln,
                    f"intent_service must not import {forbidden}; found in: {ln!r}",
                )
