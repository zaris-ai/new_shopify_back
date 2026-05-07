"""
Historical Store Intent Service.

An "intent card" in this context means a historical pattern observed in the
shop's order/product data, expressed as a cautious explanation and one
recommended action.

Deliberately excluded (use CustomerPurchaseHistory + ProductSnapshot only):
  - visitor/session intent
  - checkout intent
  - abandoned-cart intent
  - attribution / ROAS intent
  - real-time customer-behavior analytics
  - CustomerSession, PixelEvent, ProductInteraction models

Date-window note
----------------
ProductSnapshot.revenue and purchase_count are LIFETIME/all-time derived
caches (recomputed by Task 2 from all valid orders). They are NOT
period-scoped. For any card that compares a "current period" vs a "previous
period", always query CustomerPurchaseHistory filtered by order_date. Use
ProductSnapshot only for catalog metadata (status, price, inventory, title)
or as an all-time fallback explicitly labelled as such.
"""

from datetime import timedelta
from decimal import Decimal
from typing import Optional

from django.db.models import Sum

from django.utils import timezone

import logging

logger = logging.getLogger(__name__)

# ── Valid severity / confidence sets ────────────────────────────────────────

_VALID_SEVERITY = {"positive", "warning", "critical", "neutral"}
_VALID_CONFIDENCE = {"low", "medium", "high"}


# ── Date-window helpers ──────────────────────────────────────────────────────

def _get_date_window(
    start_date=None,
    end_date=None,
    default_days: int = 30,
):
    """
    Return a (start_date, end_date) pair of timezone-aware datetimes.

    If *end_date* is None it defaults to timezone.now().
    If *start_date* is None it defaults to *end_date* – *default_days*.

    Caller-supplied values are accepted as-is (they must already be
    timezone-aware; naive datetimes from callers are an error at the call
    site, not here).

    Args:
        start_date: Optional timezone-aware datetime.
        end_date:   Optional timezone-aware datetime.
        default_days: Lookback window when start_date is omitted.

    Returns:
        (start_date, end_date) both timezone-aware datetimes.
    """
    if end_date is None:
        end_date = timezone.now()
    if start_date is None:
        start_date = end_date - timedelta(days=default_days)
    return start_date, end_date


def _get_previous_period(start_date, end_date):
    """
    Return the equal-length period immediately before the given window.

    Example:
        current:  2026-04-01 → 2026-05-01  (30 days)
        previous: 2026-03-02 → 2026-04-01  (30 days)

    The previous period ends at *start_date* and has the same duration as
    the current period.

    Args:
        start_date: timezone-aware datetime (start of current period).
        end_date:   timezone-aware datetime (end of current period).

    Returns:
        (prev_start, prev_end) where prev_end == start_date.
    """
    duration = end_date - start_date
    prev_end = start_date
    prev_start = prev_end - duration
    return prev_start, prev_end


# ── Order query helper ───────────────────────────────────────────────────────

def _get_valid_orders(shop, start_date, end_date):
    """
    Return a QuerySet of valid CustomerPurchaseHistory rows for *shop*
    within the given date window.

    Filters applied:
      - customer__shop=shop          (cross-shop isolation)
      - order_date__gte=start_date
      - order_date__lte=end_date
      - is_cancelled=False
      - is_refunded=False

    Deliberately excluded:
      - cancelled orders
      - refunded orders
      - CustomerSession
      - PixelEvent
      - ProductInteraction

    Args:
        shop:       Shop instance.
        start_date: timezone-aware datetime (inclusive lower bound).
        end_date:   timezone-aware datetime (inclusive upper bound).

    Returns:
        Django QuerySet of CustomerPurchaseHistory.
    """
    from store.models import CustomerPurchaseHistory

    return CustomerPurchaseHistory.objects.filter(
        customer__shop=shop,
        order_date__gte=start_date,
        order_date__lte=end_date,
        is_cancelled=False,
        is_refunded=False,
    )


# ── Period metric helpers ────────────────────────────────────────────────────

def _get_order_period_metrics(orders) -> dict:
    """
    Compute aggregate metrics for a QuerySet of valid orders.

    Uses only CustomerPurchaseHistory.order_total.
    Does NOT use ProductSnapshot.revenue or purchase_count (those are
    lifetime caches, not period-scoped).

    Args:
        orders: QuerySet of CustomerPurchaseHistory (already filtered to
                valid, non-cancelled, non-refunded rows).

    Returns:
        {
            "orders":  int     — count of orders in the queryset,
            "revenue": Decimal — sum of order_total,
            "aov":     Decimal — revenue / orders, or Decimal("0") if orders == 0,
        }
    """
    count = orders.count()
    if count == 0:
        return {"orders": 0, "revenue": Decimal("0"), "aov": Decimal("0")}

    revenue = orders.aggregate(total=Sum("order_total"))["total"] or Decimal("0")
    aov = revenue / count
    return {"orders": count, "revenue": revenue, "aov": aov}


def _percent_change(current, previous) -> Optional[float]:
    """
    Return percentage change from *previous* to *current*, rounded to 1 dp.

    Returns None when *previous* is zero (undefined, avoid division by zero).

    Examples:
        current=80,  previous=100 → -20.0
        current=125, previous=100 →  25.0
        previous=0               → None

    Args:
        current:  Decimal or numeric — current-period value.
        previous: Decimal or numeric — previous-period value.

    Returns:
        float | None
    """
    previous = Decimal(str(previous))
    current = Decimal(str(current))
    if previous <= Decimal("0"):
        return None
    change = ((current - previous) / previous) * Decimal("100")
    return round(float(change), 1)


# ── Card builder helper ──────────────────────────────────────────────────────

def _build_card(
    *,
    card_id: str,
    card_type: str,
    severity: str,
    title: str,
    summary: str,
    evidence=None,
    action: str,
    confidence: str,
) -> dict:
    """
    Build a single intent-card dict with validation and safe defaults.

    Card schema:
        {
            "id":         str,
            "type":       str,
            "severity":   "positive" | "warning" | "critical" | "neutral",
            "title":      str,
            "summary":    str,
            "evidence":   dict,
            "action":     str,
            "confidence": "low" | "medium" | "high",
        }

    Safety rules applied:
      - Unknown severity  → "neutral"
      - Unknown confidence → "low"
      - None evidence     → {}
      - Non-dict evidence → {} (logged as a warning)
      - title, summary, action coerced to str

    Args:
        card_id:    Unique string identifier for this card instance.
        card_type:  Machine-readable card type slug (e.g. "sales_momentum").
        severity:   One of "positive", "warning", "critical", "neutral".
        title:      Short human-readable title.
        summary:    Explanation sentence(s).
        evidence:   Dict of supporting data (JSON-serializable values).
        action:     One recommended action for the merchant.
        confidence: One of "low", "medium", "high".

    Returns:
        Dict conforming to the intent-card schema.
    """
    # Severity guard
    if severity not in _VALID_SEVERITY:
        logger.warning(
            "_build_card: unknown severity %r for card_id=%r; defaulting to 'neutral'.",
            severity,
            card_id,
        )
        severity = "neutral"

    # Confidence guard
    if confidence not in _VALID_CONFIDENCE:
        logger.warning(
            "_build_card: unknown confidence %r for card_id=%r; defaulting to 'low'.",
            confidence,
            card_id,
        )
        confidence = "low"

    # Evidence guard
    if evidence is None:
        evidence = {}
    elif not isinstance(evidence, dict):
        logger.warning(
            "_build_card: evidence for card_id=%r is not a dict (got %r); defaulting to {}.",
            card_id,
            type(evidence).__name__,
        )
        evidence = {}

    return {
        "id": str(card_id),
        "type": str(card_type),
        "severity": severity,
        "title": str(title),
        "summary": str(summary),
        "evidence": evidence,
        "action": str(action),
        "confidence": confidence,
    }


# ── Sales Momentum rule ──────────────────────────────────────────────────────

def _sales_momentum_card(shop, start_date, end_date, current_orders) -> list:
    """
    Compare current-period revenue vs the previous equal-length period.

    Triggers a declining card when current revenue is < 80% of previous
    revenue, and a growing card when current revenue is > 120% of previous
    revenue. No card is emitted when the change is within ±20%, when the
    previous period has zero revenue, or when the current period has no
    valid orders.

    Sources: CustomerPurchaseHistory.order_total only.
    Not used: ProductSnapshot.revenue (lifetime cache, not period-scoped).

    Args:
        shop:           Shop instance.
        start_date:     Start of the current period (timezone-aware).
        end_date:       End of the current period (timezone-aware).
        current_orders: Pre-fetched QuerySet of valid current-period orders.

    Returns:
        List of 0 or 1 intent-card dicts.
    """
    current = _get_order_period_metrics(current_orders)
    if current["orders"] == 0:
        return []

    prev_start, prev_end = _get_previous_period(start_date, end_date)
    prev_orders_qs = _get_valid_orders(shop, prev_start, prev_end)
    previous = _get_order_period_metrics(prev_orders_qs)

    if previous["revenue"] <= Decimal("0"):
        return []

    period_days = int((end_date - start_date).total_seconds() / 86400)
    pct = _percent_change(current["revenue"], previous["revenue"])
    if pct is None:
        return []

    confidence = (
        "high"
        if previous["orders"] >= 5 and current["orders"] >= 5
        else "medium"
    )

    evidence = {
        "current_revenue": round(float(current["revenue"]), 2),
        "previous_revenue": round(float(previous["revenue"]), 2),
        "revenue_change_percent": pct,
        "current_orders": current["orders"],
        "previous_orders": previous["orders"],
        "period_days": period_days,
    }

    abs_pct = abs(pct)

    if current["revenue"] < previous["revenue"] * Decimal("0.80"):
        return [_build_card(
            card_id="sales_momentum_declining",
            card_type="sales_momentum",
            severity="warning",
            title=f"Sales are down {abs_pct:.0f}% vs the previous period",
            summary=(
                "Your store generated less revenue than the previous equal period. "
                "This may reflect weaker demand, fewer campaigns, seasonality, "
                "or product mix changes."
            ),
            evidence=evidence,
            action="Review the products and campaigns that drove revenue in the previous period.",
            confidence=confidence,
        )]

    if current["revenue"] > previous["revenue"] * Decimal("1.20"):
        return [_build_card(
            card_id="sales_momentum_growing",
            card_type="sales_momentum",
            severity="positive",
            title=f"Sales are up {abs_pct:.0f}% vs the previous period",
            summary=(
                "Your store generated more revenue than the previous equal period. "
                "This may reflect stronger demand, better offers, seasonality, "
                "or product mix changes."
            ),
            evidence=evidence,
            action="Keep focus on the products and offers contributing to this growth.",
            confidence=confidence,
        )]

    return []


# ── AOV Shift rule ───────────────────────────────────────────────────────────

def _aov_shift_card(shop, start_date, end_date, current_orders) -> list:
    """
    Compare current-period AOV vs the previous equal-length period.

    Triggers a declining card when current AOV is < 85% of previous AOV,
    and a growing card when current AOV is > 115% of previous AOV. No card
    is emitted when the change is within ±15%, when the previous period has
    zero orders, or when the current period has no valid orders.

    AOV is derived from CustomerPurchaseHistory.order_total only.
    Not used: ProductSnapshot.revenue (lifetime cache, not period-scoped).

    Args:
        shop:           Shop instance.
        start_date:     Start of the current period (timezone-aware).
        end_date:       End of the current period (timezone-aware).
        current_orders: Pre-fetched QuerySet of valid current-period orders.

    Returns:
        List of 0 or 1 intent-card dicts.
    """
    current = _get_order_period_metrics(current_orders)
    if current["orders"] == 0:
        return []

    prev_start, prev_end = _get_previous_period(start_date, end_date)
    prev_orders_qs = _get_valid_orders(shop, prev_start, prev_end)
    previous = _get_order_period_metrics(prev_orders_qs)

    if previous["orders"] == 0 or previous["aov"] <= Decimal("0"):
        return []

    period_days = int((end_date - start_date).total_seconds() / 86400)
    pct = _percent_change(current["aov"], previous["aov"])
    if pct is None:
        return []

    confidence = (
        "high"
        if previous["orders"] >= 10 and current["orders"] >= 10
        else "medium"
    )

    evidence = {
        "current_aov": round(float(current["aov"]), 2),
        "previous_aov": round(float(previous["aov"]), 2),
        "aov_change_percent": pct,
        "current_orders": current["orders"],
        "previous_orders": previous["orders"],
        "period_days": period_days,
    }

    abs_pct = abs(pct)

    if current["aov"] < previous["aov"] * Decimal("0.85"):
        return [_build_card(
            card_id="aov_declining",
            card_type="aov_shift",
            severity="warning",
            title=f"Average order value is down {abs_pct:.0f}%",
            summary=(
                "Customers are spending less per order compared with the previous "
                "equal period. This may reflect smaller baskets, discounting, or "
                "a shift toward lower-priced products."
            ),
            evidence=evidence,
            action=(
                "Test bundles, quantity breaks, or a free-shipping threshold "
                "to lift basket size."
            ),
            confidence=confidence,
        )]

    if current["aov"] > previous["aov"] * Decimal("1.15"):
        return [_build_card(
            card_id="aov_growing",
            card_type="aov_shift",
            severity="positive",
            title=f"Average order value is up {abs_pct:.0f}%",
            summary=(
                "Customers are spending more per order compared with the previous "
                "equal period. This may reflect stronger bundles, higher-priced "
                "products, or better offer structure."
            ),
            evidence=evidence,
            action=(
                "Identify which products or bundles contributed to the larger orders."
            ),
            confidence=confidence,
        )]

    return []


# ── Product-level helpers ────────────────────────────────────────────────────

def _normalize_product_id(value) -> "str | None":
    """
    Normalize a Shopify product ID to a plain numeric string.

    Handles both REST numeric IDs and GraphQL GID strings:
        gid://shopify/Product/123456789 → "123456789"
        "123456789"                     → "123456789"
        123456789                       → "123456789"

    Returns None for empty, None, or unresolvable values.
    """
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.startswith("gid://"):
        segment = s.split("/")[-1].strip()
        return segment if segment else None
    return s


def _get_product_period_metrics(orders) -> dict:
    """
    Aggregate product-level revenue and units from a valid-order QuerySet.

    Reads CustomerPurchaseHistory.products_purchased for each order.
    Expected line-item shape per element:
        {"id": "123", "title": "...", "price": "29.99", "quantity": 2}

    Rules:
    - Revenue per line item = price * quantity  (Decimal arithmetic).
    - Each order is counted once per product regardless of how many line
      items for the same product exist in that order.
    - Malformed items are skipped silently (logged at DEBUG).
    - Does NOT read ProductSnapshot.revenue or ProductSnapshot.purchase_count.

    Returns:
        {
            "products": {
                "<product_id>": {
                    "product_id": str,
                    "title":      str,
                    "revenue":    Decimal,
                    "units":      int,
                    "orders":     int,
                }
            },
            "total_product_revenue": Decimal,
            "total_units":           int,
            "line_items_seen":       int,
            "line_items_skipped":    int,
        }
    """
    products: dict = {}
    total_product_revenue = Decimal("0")
    total_units = 0
    line_items_seen = 0
    line_items_skipped = 0

    for order in orders:
        items = order.products_purchased
        if not isinstance(items, list):
            continue

        # Track which product IDs we've already counted for this order
        seen_in_order: set = set()

        for item in items:
            line_items_seen += 1
            if not isinstance(item, dict):
                line_items_skipped += 1
                continue

            raw_id = item.get("id")
            pid = _normalize_product_id(raw_id)
            if not pid:
                line_items_skipped += 1
                logger.debug("_get_product_period_metrics: skipping item with missing/invalid id %r", raw_id)
                continue

            try:
                price = Decimal(str(item.get("price", "0") or "0"))
            except Exception:
                line_items_skipped += 1
                logger.debug("_get_product_period_metrics: skipping item %r — invalid price", pid)
                continue

            try:
                quantity = int(item.get("quantity", 0) or 0)
            except (TypeError, ValueError):
                line_items_skipped += 1
                logger.debug("_get_product_period_metrics: skipping item %r — invalid quantity", pid)
                continue

            if quantity <= 0:
                line_items_skipped += 1
                continue

            line_revenue = price * Decimal(quantity)
            title = str(item.get("title") or "")

            if pid not in products:
                products[pid] = {
                    "product_id": pid,
                    "title": title,
                    "revenue": Decimal("0"),
                    "units": 0,
                    "orders": 0,
                }

            products[pid]["revenue"] += line_revenue
            products[pid]["units"] += quantity

            # Count this order once per product
            if pid not in seen_in_order:
                products[pid]["orders"] += 1
                seen_in_order.add(pid)

            total_product_revenue += line_revenue
            total_units += quantity

    return {
        "products": products,
        "total_product_revenue": total_product_revenue,
        "total_units": total_units,
        "line_items_seen": line_items_seen,
        "line_items_skipped": line_items_skipped,
    }


# ── Revenue Concentration rule ───────────────────────────────────────────────

def _revenue_concentration_card(shop, start_date, end_date, current_orders) -> list:
    """
    Detect when a small fraction of products generates most of the revenue.

    Uses CustomerPurchaseHistory.products_purchased for all period revenue.
    Does NOT use ProductSnapshot.revenue or ProductSnapshot.purchase_count.

    Trigger conditions (all must be true):
    - sold_product_count >= 3
    - total_product_revenue > 0
    - revenue share of top-20% products >= 70%

    Severity:
    - critical if top_share >= 90%
    - warning  if top_share >= 70%

    Args:
        shop:           Shop instance.
        start_date:     Start of the current period (timezone-aware).
        end_date:       End of the current period (timezone-aware).
        current_orders: Pre-fetched QuerySet of valid current-period orders.

    Returns:
        List of 0 or 1 intent-card dicts.
    """
    import math

    current_order_count = current_orders.count()
    if current_order_count == 0:
        return []

    metrics = _get_product_period_metrics(current_orders)
    products = metrics["products"]
    total_revenue = metrics["total_product_revenue"]
    sold_count = len(products)

    if sold_count < 3 or total_revenue <= Decimal("0"):
        return []

    # Sort by revenue descending
    sorted_products = sorted(products.values(), key=lambda p: p["revenue"], reverse=True)
    top_count = max(1, math.ceil(sold_count * 0.20))
    top_revenue = sum((p["revenue"] for p in sorted_products[:top_count]), Decimal("0"))
    top_share = float(top_revenue / total_revenue)

    if top_share < 0.70:
        return []

    period_days = int((end_date - start_date).total_seconds() / 86400)
    top_share_pct = round(top_share * 100, 1)

    severity = "critical" if top_share >= 0.90 else "warning"
    confidence = (
        "high"
        if current_order_count >= 10 and sold_count >= 5
        else "medium"
    )

    top_products_evidence = [
        {
            "product_id": p["product_id"],
            "title": p["title"],
            "revenue": round(float(p["revenue"]), 2),
            "units": p["units"],
        }
        for p in sorted_products[:top_count]
    ]

    evidence = {
        "sold_product_count": sold_count,
        "top_product_count": top_count,
        "top_revenue_share_percent": top_share_pct,
        "total_product_revenue": round(float(total_revenue), 2),
        "top_products": top_products_evidence,
        "period_days": period_days,
    }

    return [_build_card(
        card_id="revenue_concentration",
        card_type="product_concentration",
        severity=severity,
        title=f"{top_count} product{'s' if top_count != 1 else ''} drive {top_share_pct:.0f}% of revenue",
        summary=(
            "Revenue in this period is concentrated in a small part of your catalog. "
            "This creates dependency risk if one top product slows down or goes out of stock."
        ),
        evidence=evidence,
        action="Promote or bundle mid-tier products with top sellers to reduce dependency.",
        confidence=confidence,
    )]


# ── Inactive Active Products rule ────────────────────────────────────────────

def _inactive_products_card(shop, start_date, end_date, current_orders) -> list:
    """
    Detect active catalog products that had no sales in the current period.

    Active product metadata is read from ProductSnapshot (status filter only).
    Sold product IDs are derived from CustomerPurchaseHistory.products_purchased.
    ProductSnapshot.purchase_count and ProductSnapshot.revenue are NOT used.

    New-product guard: products published during the current period are excluded
    (they may not have had enough time to sell).

    Trigger conditions (all must be true):
    - eligible_active_product_count >= 5
    - inactive_count >= 3
    - inactive_ratio >= 20%

    Severity:
    - critical if inactive_ratio >= 50% and inactive_count >= 10
    - warning  otherwise

    Args:
        shop:           Shop instance.
        start_date:     Start of the current period (timezone-aware).
        end_date:       End of the current period (timezone-aware).
        current_orders: Pre-fetched QuerySet of valid current-period orders.

    Returns:
        List of 0 or 1 intent-card dicts.
    """
    from store.models import ProductSnapshot

    current_order_count = current_orders.count()
    if current_order_count == 0:
        return []

    # Active catalog metadata only — not using .revenue or .purchase_count
    active_products = list(
        ProductSnapshot.objects.filter(shop=shop, status__iexact="active")
        .only("shopify_product_id", "title", "handle", "published_at")
    )
    active_count = len(active_products)

    # Sold product IDs in this period (from order line items)
    metrics = _get_product_period_metrics(current_orders)
    sold_ids = set(metrics["products"].keys())

    # Eligible active products: exclude those published during the current period
    eligible = []
    for snap in active_products:
        if snap.published_at is not None and snap.published_at >= start_date:
            continue  # too new — not enough time to have sales
        eligible.append(snap)

    eligible_count = len(eligible)
    if eligible_count < 5:
        return []

    # Inactive = eligible active products with no sales this period
    inactive = []
    for snap in eligible:
        pid = _normalize_product_id(snap.shopify_product_id)
        if pid not in sold_ids:
            inactive.append(snap)

    inactive_count = len(inactive)
    if inactive_count < 3:
        return []

    inactive_ratio = inactive_count / eligible_count
    if inactive_ratio < 0.20:
        return []

    period_days = int((end_date - start_date).total_seconds() / 86400)
    inactive_ratio_pct = round(inactive_ratio * 100, 1)

    severity = (
        "critical"
        if inactive_ratio >= 0.50 and inactive_count >= 10
        else "warning"
    )
    confidence = (
        "high"
        if current_order_count >= 10 and eligible_count >= 10
        else "medium"
    )

    # Sample up to 5 inactive products for evidence
    sample = inactive[:5]
    sample_evidence = [
        {
            "product_id": _normalize_product_id(s.shopify_product_id) or s.shopify_product_id,
            "title": s.title,
            "handle": s.handle,
            "published_at": s.published_at.isoformat() if s.published_at else None,
        }
        for s in sample
    ]

    evidence = {
        "active_product_count": active_count,
        "eligible_active_product_count": eligible_count,
        "inactive_product_count": inactive_count,
        "inactive_ratio_percent": inactive_ratio_pct,
        "sample_inactive_products": sample_evidence,
        "period_days": period_days,
    }

    return [_build_card(
        card_id="inactive_active_products",
        card_type="inactive_products",
        severity=severity,
        title=f"{inactive_count} active product{'s' if inactive_count != 1 else ''} had no sales this period",
        summary=(
            "Some active products did not generate sales in the selected period. "
            "These products may need better positioning, pricing, bundling, or removal."
        ),
        evidence=evidence,
        action=(
            "Review inactive products and decide whether to improve, discount, "
            "bundle, or remove them."
        ),
        confidence=confidence,
    )]


# ── Low-Stock Selling Products rule ─────────────────────────────────────────

LOW_STOCK_THRESHOLD = 10


def _low_stock_selling_products_card(shop, start_date, end_date, current_orders) -> list:
    """
    Detect products that sold in the current period and currently have low
    available inventory.

    Sales-in-period data is derived exclusively from
    CustomerPurchaseHistory.products_purchased (via _get_product_period_metrics).
    Inventory data is read from ProductSnapshot.inventory_quantity.
    ProductSnapshot revenue and purchase_count fields are NOT used.

    Matching:
    - Normalize sold product IDs and ProductSnapshot.shopify_product_id with
      _normalize_product_id.
    - Prefer numeric snapshot when both numeric and legacy-GID snapshots exist.

    Trigger: low_stock_selling_product_count >= 1

    Severity:
    - critical if any matching product has inventory_quantity <= 0
    - warning  otherwise

    Confidence:
    - high   if current_order_count >= 10 and low_stock_selling_product_count >= 2
    - medium otherwise

    Args:
        shop:           Shop instance.
        start_date:     Start of the current period (timezone-aware).
        end_date:       End of the current period (timezone-aware).
        current_orders: Pre-fetched QuerySet of valid current-period orders.

    Returns:
        List of 0 or 1 intent-card dicts.
    """
    from store.models import ProductSnapshot

    current_order_count = current_orders.count()
    if current_order_count == 0:
        return []

    # Period-scoped sold products from order line items
    metrics = _get_product_period_metrics(current_orders)
    sold_products = metrics["products"]  # {normalized_pid: {revenue, units, orders, title}}
    sold_count = len(sold_products)
    if sold_count == 0:
        return []

    # Active catalog snapshots — only fields we need
    active_snaps = list(
        ProductSnapshot.objects.filter(shop=shop, status__iexact="active")
        .only("shopify_product_id", "title", "handle", "inventory_quantity")
    )

    # Build a map: normalized_pid -> snapshot
    # When both numeric and GID-style snapshots resolve to the same ID,
    # prefer whichever is already numeric (no gid:// prefix).
    snap_map: dict = {}
    for snap in active_snaps:
        raw = snap.shopify_product_id or ""
        norm = _normalize_product_id(raw)
        if norm is None:
            continue
        existing = snap_map.get(norm)
        if existing is None:
            snap_map[norm] = snap
        else:
            # Prefer the snapshot whose raw ID is purely numeric
            if not raw.startswith("gid://"):
                snap_map[norm] = snap

    period_days = int((end_date - start_date).total_seconds() / 86400)

    low_stock: list = []
    missing_snapshot = 0

    for pid, pdata in sold_products.items():
        snap = snap_map.get(pid)
        if snap is None:
            missing_snapshot += 1
            continue
        inv = snap.inventory_quantity
        if inv is None:
            continue
        if inv < LOW_STOCK_THRESHOLD:
            low_stock.append(
                {
                    "product_id": pid,
                    "title": snap.title or pdata.get("title", ""),
                    "handle": snap.handle,
                    "inventory_quantity": inv,
                    "recent_units_sold": pdata["units"],
                    "recent_revenue": float(pdata["revenue"]),
                    "_snap": snap,  # internal only, stripped before returning
                }
            )

    if not low_stock:
        return []

    # Sort: lowest inventory first, then highest revenue, then highest units
    low_stock.sort(
        key=lambda x: (x["inventory_quantity"], -x["recent_revenue"], -x["recent_units_sold"])
    )

    count = len(low_stock)
    any_zero_or_negative = any(p["inventory_quantity"] <= 0 for p in low_stock)
    severity = "critical" if any_zero_or_negative else "warning"
    confidence = "high" if current_order_count >= 10 else "medium"

    title_count = f"{count} selling product{'s' if count != 1 else ''}"
    title = f"{title_count} {'are' if count != 1 else 'is'} low on stock"

    sample = [
        {
            "product_id": p["product_id"],
            "title": p["title"],
            "handle": p["handle"],
            "inventory_quantity": p["inventory_quantity"],
            "recent_units_sold": p["recent_units_sold"],
            "recent_revenue": p["recent_revenue"],
        }
        for p in low_stock[:5]
    ]

    evidence = {
        "low_stock_threshold": LOW_STOCK_THRESHOLD,
        "low_stock_product_count": count,
        "sold_product_count": sold_count,
        "products_missing_snapshot": missing_snapshot,
        "period_days": period_days,
        "sample_low_stock_products": sample,
    }

    return [_build_card(
        card_id="low_stock_selling_products",
        card_type="inventory_risk",
        severity=severity,
        title=title,
        summary=(
            "These products generated sales in the selected period and currently "
            "have low available inventory. If they run out, revenue may slow down."
        ),
        evidence=evidence,
        action=(
            "Restock these products or reduce promotion pressure until "
            "inventory is stable."
        ),
        confidence=confidence,
    )]


# ── Main service ─────────────────────────────────────────────────────────────

class StoreIntentService:
    """
    Generate historical intent cards for a shop.

    Intent cards surface historical patterns from order/product data with
    a cautious explanation and one recommended action.

    This skeleton defines the contract and helpers only. Specific rule
    implementations (sales momentum, AOV shift, revenue concentration,
    inactive products, low-stock) are added in subsequent tasks.

    Important: all period-scoped cards must use CustomerPurchaseHistory
    filtered by order_date. ProductSnapshot.revenue / purchase_count are
    lifetime caches, not period-scoped metrics.
    """

    @staticmethod
    def get_intent_cards(
        shop,
        start_date=None,
        end_date=None,
        limit: int = 5,
    ) -> list:
        """
        Return intent cards for *shop* within the given date window.

        Args:
            shop:       Shop instance.
            start_date: Optional timezone-aware datetime.
            end_date:   Optional timezone-aware datetime.
            limit:      Maximum number of cards to return.

        Returns:
            List of intent-card dicts. Returns [] when there are no valid
            orders in the period (frontend decides whether to show an empty
            state rather than being forced to render a neutral placeholder).
        """
        start_date, end_date = _get_date_window(start_date, end_date, default_days=30)

        valid_orders = _get_valid_orders(shop, start_date, end_date)
        order_count = valid_orders.count()

        if order_count == 0:
            logger.debug(
                "StoreIntentService: no valid orders for shop=%s in [%s, %s]; returning [].",
                shop.shopify_domain,
                start_date.date(),
                end_date.date(),
            )
            return []

        # ── Rule implementations ──────────────────────────────────────
        # Priority order: Sales Momentum, AOV Shift,
        #                 Revenue Concentration, Inactive Active Products.
        # Each rule returns [] or [card].
        # ─────────────────────────────────────────────────────────────

        cards: list = []
        cards.extend(_sales_momentum_card(shop, start_date, end_date, valid_orders))
        cards.extend(_aov_shift_card(shop, start_date, end_date, valid_orders))
        cards.extend(_revenue_concentration_card(shop, start_date, end_date, valid_orders))
        cards.extend(_inactive_products_card(shop, start_date, end_date, valid_orders))
        cards.extend(_low_stock_selling_products_card(shop, start_date, end_date, valid_orders))

        return cards[:limit]
