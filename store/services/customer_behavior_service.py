"""
Customer Behavior Service - Analyze customer behavior and generate insights
"""

from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django.db import models
from django.db.models import Count, Sum, Avg, F
from typing import Dict, List, Optional
from dateutil import parser as dateutil_parser
import logging

logger = logging.getLogger(__name__)


class CustomerBehaviorService:
    """Analyze customer behavior and generate personalized insights"""

    def __init__(self, shop):
        """
        Initialize the service with a shop.

        Args:
            shop: Shop instance
        """
        self.shop = shop

    @staticmethod
    def _parse_shopify_datetime(dt_string):
        """
        Parse a Shopify datetime string into a timezone-aware datetime.

        IMPORTANT: This method intentionally raises on None or unparseable
        input instead of falling back to timezone.now().  A silent fallback
        caused production data corruption where all orders in a sync batch
        received the sync-run timestamp instead of their real Shopify dates.

        Args:
            dt_string: ISO 8601 datetime string from Shopify
                       (e.g., "2025-01-15T10:30:00-05:00")

        Returns:
            timezone-aware datetime

        Raises:
            ValueError: if dt_string is None, empty, or unparseable
        """
        if not dt_string:
            raise ValueError(
                "Shopify datetime is None/empty — refusing to fall back to now(). "
                "Caller must provide a valid timestamp for analytics accuracy."
            )
        try:
            parsed = dateutil_parser.isoparse(dt_string)
            # Ensure timezone-aware
            if parsed.tzinfo is None:
                parsed = timezone.make_aware(parsed)
            return parsed
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"Could not parse Shopify datetime '{dt_string}': {exc}"
            ) from exc

    def process_order(self, order_data: dict) -> Optional["CustomerProfile"]:
        """
        Process new order to update customer profile.

        IMPORTANT: Customer data is optional. If no customer info is available,
        the order is still persisted under an anonymous customer profile so
        analytics remain accurate.

        Args:
            order_data: Shopify order webhook data (REST format)

        Returns:
            CustomerProfile instance or None
        """
        from store.models import CustomerProfile, CustomerPurchaseHistory, ProductSnapshot

        # ── Central test-order guard ───────────────────────────────
        # Reject test orders at the persistence layer regardless of caller.
        if order_data.get("test", False):
            logger.info(
                f"Skipping test order {order_data.get('id')} at persistence level"
            )
            return None

        customer_data = order_data.get("customer", {})
        if customer_data and customer_data.get("id"):
            customer_id = str(customer_data["id"])
            customer_email = customer_data.get("email", "") or ""
            customer_first = customer_data.get("first_name", "") or ""
            customer_last = customer_data.get("last_name", "") or ""
        else:
            customer_id = "__anonymous__"
            customer_email = ""
            customer_first = "Anonymous"
            customer_last = "Customer"

        # Get or create customer profile
        customer, created = CustomerProfile.objects.get_or_create(
            shop=self.shop,
            shopify_customer_id=customer_id,
            defaults={
                "email": customer_email or None,
                "first_name": customer_first,
                "last_name": customer_last,
            },
        )

        if created:
            logger.info(f"Created new customer profile: {customer_email or customer_id}")

        # Record purchase
        order_total = Decimal(str(order_data.get("total_price", 0)))

        # Extract product information
        products = []
        categories = []
        for item in order_data.get("line_items", []):
            product_info = {
                "id": str(item.get("product_id", "")),
                "title": item.get("title", ""),
                "price": str(item.get("price", 0)),
                "quantity": item.get("quantity", 1),
            }
            products.append(product_info)

            # Extract category if available
            if item.get("product_type"):
                categories.append(item["product_type"])

        # Get discount information
        discount_codes = order_data.get("discount_codes", [])
        discount_code = discount_codes[0].get("code", "") if discount_codes else ""
        discount_amount = Decimal(str(order_data.get("total_discounts", 0)))

        # Use Shopify's actual order timestamp, NOT timezone.now()
        try:
            order_date = self._parse_shopify_datetime(
                order_data.get("created_at")
            )
        except ValueError:
            logger.error(
                f"Order {order_data.get('id')} has no parseable created_at "
                f"timestamp — skipping to prevent analytics corruption."
            )
            return None

        # Determine cancellation/refund status from order data
        is_cancelled = order_data.get("cancelled_at") is not None
        cancelled_at = None
        if is_cancelled:
            try:
                cancelled_at = self._parse_shopify_datetime(order_data["cancelled_at"])
            except ValueError:
                logger.warning(f"Order {order_data.get('id')} cancelled_at unparseable, storing None")
        financial_status = order_data.get("financial_status", "")
        is_refunded = financial_status in ("refunded", "partially_refunded")

        # ── Shop-scoped idempotent upsert ──────────────────────────
        # Look up by shopify_order_id across ALL customers for this shop
        # to prevent the same Shopify order being stored under different
        # customer profiles (e.g. __anonymous__ from sync vs real customer
        # from webhook).
        shopify_oid = str(order_data["id"])
        defaults = {
            "customer": customer,
            "order_number": order_data.get("name", ""),
            "order_date": order_date,
            "order_total": order_total,
            "products_purchased": products,
            "categories_purchased": list(set(categories)),
            "discount_code_used": discount_code,
            "discount_amount": discount_amount,
            "fulfillment_status": order_data.get("fulfillment_status", "unfulfilled") or "unfulfilled",
            "is_cancelled": is_cancelled,
            "cancelled_at": cancelled_at,
            "is_refunded": is_refunded,
            "financial_status": financial_status,
            "currency": order_data.get("currency", ""),
        }

        existing = (
            CustomerPurchaseHistory.objects
            .filter(customer__shop=self.shop, shopify_order_id=shopify_oid)
            .select_related("customer")
            .first()
        )

        if existing:
            if customer_id != "__anonymous__" or existing.customer.shopify_customer_id == "__anonymous__":
                for field, value in defaults.items():
                    setattr(existing, field, value)
                existing.save()
            else:
                defaults.pop("customer")
                for field, value in defaults.items():
                    setattr(existing, field, value)
                existing.save()
            purchase = existing
            purchase_created = False
        else:
            purchase = CustomerPurchaseHistory.objects.create(
                shopify_order_id=shopify_oid,
                **defaults,
            )
            purchase_created = True

        action = "Created" if purchase_created else "Updated"
        logger.info(f"{action} purchase for {customer_email or customer_id}: ${order_total}")

        # ── Update ProductSnapshot analytics from line items ────────
        if not is_cancelled and not is_refunded:
            # Build line items in GraphQL-compatible format for shared helper
            graphql_line_items = []
            for item in order_data.get("line_items", []):
                graphql_line_items.append({
                    "product": {"id": str(item.get("product_id", ""))},
                    "quantity": item.get("quantity", 1),
                    "discountedPrice": str(item.get("price", 0)),
                    "originalPrice": str(item.get("price", 0)),
                })
            self._update_product_snapshots_from_line_items(
                graphql_line_items,
                is_new_order=purchase_created,
            )

        # Update customer metrics
        self.update_customer_metrics(customer)

        # Calculate customer segment
        self.calculate_customer_segment(customer)

        # Update preferred categories
        self._update_customer_preferences(customer)

        return customer

    def process_order_graphql(self, order_data: dict) -> Optional["CustomerProfile"]:
        """
        Process new order using GraphQL data format to update customer profile
        and product analytics.
        
        This method handles order data fetched via GraphQL API instead of webhook payload.
        Similar to process_order but adapted for GraphQL response structure.

        IMPORTANT: 
        - Customer data is optional. If no customer info is available
          (e.g., because read_customers scope is not granted), the order is still
          persisted under an anonymous customer profile so analytics remain accurate.
        - All orders (including test orders) are persisted with the is_test field set.
          Filter test orders in queries using is_test=False if needed.

        Args:
            order_data: Order data from GraphQL query (transformed format)

        Returns:
            CustomerProfile instance or None
        """
        from store.models import CustomerProfile, CustomerPurchaseHistory, ProductSnapshot

        customer_data = order_data.get("customer")
        
        # Determine customer identity — use anonymous fallback if no customer data
        if customer_data and customer_data.get("id"):
            customer_id = str(customer_data["id"])
            customer_email = customer_data.get("email", "") or ""
            customer_first = customer_data.get("firstName", "") or ""
            customer_last = customer_data.get("lastName", "") or ""
        else:
            # Anonymous customer: use a per-shop sentinel so orders are still tracked.
            customer_id = "__anonymous__"
            customer_email = ""
            customer_first = "Anonymous"
            customer_last = "Customer"

        # Get or create customer profile
        customer, created = CustomerProfile.objects.get_or_create(
            shop=self.shop,
            shopify_customer_id=customer_id,
            defaults={
                "email": customer_email or None,
                "first_name": customer_first,
                "last_name": customer_last,
            },
        )

        if created:
            logger.info(f"Created new customer profile: {customer_email or customer_id}")

        # Record purchase
        order_total = Decimal(str(order_data.get("totalPrice", 0)))

        # Extract product information from GraphQL format
        products = []
        categories = []
        for item in order_data.get("lineItems", []):
            product_info = item.get("product", {})
            product_data = {
                "id": str(product_info.get("id", "")),
                "title": item.get("title", ""),
                "price": str(item.get("discountedPrice", item.get("originalPrice", 0))),
                "quantity": item.get("quantity", 1),
            }
            products.append(product_data)

            # Extract category if available
            if product_info.get("productType"):
                categories.append(product_info["productType"])

        # Get discount information from GraphQL format
        discount_codes = order_data.get("discountCodes", [])
        discount_code = discount_codes[0] if discount_codes else ""
        discount_amount = Decimal(str(order_data.get("totalDiscounts", 0)))

        # Use Shopify's actual order timestamp, NOT timezone.now()
        # Prefer processedAt (when payment was processed), fall back to createdAt
        try:
            order_date = self._parse_shopify_datetime(
                order_data.get("processedAt") or order_data.get("createdAt")
            )
        except ValueError:
            logger.error(
                f"Order {order_data.get('id')} has no parseable processedAt or "
                f"createdAt timestamp — skipping to prevent analytics corruption."
            )
            return None

        # Determine cancellation/refund status from GraphQL data
        is_cancelled = order_data.get("cancelledAt") is not None
        cancelled_at = None
        if is_cancelled:
            try:
                cancelled_at = self._parse_shopify_datetime(order_data["cancelledAt"])
            except ValueError:
                logger.warning(f"Order {order_data.get('id')} cancelledAt unparseable, storing None")
        financial_status = order_data.get("financialStatus", "") or ""
        is_refunded = financial_status.upper() in ("REFUNDED", "PARTIALLY_REFUNDED")
        # Key is "fulfillmentStatus" after GraphQL transform (not "displayFulfillmentStatus")
        fulfillment_status = order_data.get("fulfillmentStatus", "unfulfilled") or "unfulfilled"

        # ── Shop-scoped idempotent upsert ──────────────────────────
        # Look up by shopify_order_id across ALL customers for this shop
        # to prevent the same Shopify order being stored under different
        # customer profiles (e.g. __anonymous__ from sync vs real customer
        # from webhook).
        shopify_oid = str(order_data["id"])
        defaults = {
            "customer": customer,
            "order_number": order_data.get("name", ""),
            "order_date": order_date,
            "order_total": order_total,
            "products_purchased": products,
            "categories_purchased": list(set(categories)),
            "discount_code_used": discount_code,
            "discount_amount": discount_amount,
            "fulfillment_status": fulfillment_status,
            "is_cancelled": is_cancelled,
            "cancelled_at": cancelled_at,
            "is_refunded": is_refunded,
            "is_test": order_data.get("test", False),
            "financial_status": financial_status,
            "currency": order_data.get("currency", ""),
        }

        existing = (
            CustomerPurchaseHistory.objects
            .filter(customer__shop=self.shop, shopify_order_id=shopify_oid)
            .select_related("customer")
            .first()
        )

        if existing:
            # Update the existing row (may reassign to a different customer
            # if we now have better customer data, e.g. real vs anonymous).
            # Prefer keeping the non-anonymous customer.
            if customer_id != "__anonymous__" or existing.customer.shopify_customer_id == "__anonymous__":
                for field, value in defaults.items():
                    setattr(existing, field, value)
                existing.save()
            else:
                # Existing row has real customer, incoming is anonymous — only
                # update order fields, keep the real customer association.
                defaults.pop("customer")
                for field, value in defaults.items():
                    setattr(existing, field, value)
                existing.save()
            purchase = existing
            purchase_created = False
        else:
            purchase = CustomerPurchaseHistory.objects.create(
                shopify_order_id=shopify_oid,
                **defaults,
            )
            purchase_created = True

        action = "Created" if purchase_created else "Updated"
        logger.info(f"{action} purchase (GraphQL) for {customer_email or customer_id}: ${order_total}")

        # ── Update ProductSnapshot analytics from line items ────────
        # Only count towards product metrics for non-cancelled, non-refunded orders.
        # On update (purchase_created=False), snapshot deltas are handled via
        # a full recalc to avoid double-counting.
        if not is_cancelled and not is_refunded:
            self._update_product_snapshots_from_line_items(
                order_data.get("lineItems", []),
                is_new_order=purchase_created,
            )

        # Update customer metrics
        self.update_customer_metrics(customer)

        # Calculate customer segment
        self.calculate_customer_segment(customer)

        # Update preferred categories
        self._update_customer_preferences(customer)

        return customer

    def _update_product_snapshots_from_line_items(
        self, line_items: list, is_new_order: bool = True
    ):
        """
        Update ProductSnapshot.purchase_count and .revenue from order line items.

        Uses atomic F() expressions to avoid race conditions.
        Only increments on truly new orders (purchase_created=True) to prevent
        double-counting from duplicate webhooks or re-syncs.

        Args:
            line_items: List of line item dicts from GraphQL transform
            is_new_order: True if this is the first time we're persisting this order
        """
        from store.models import ProductSnapshot

        if not is_new_order:
            # Order was already persisted before (update_or_create matched).
            # We do NOT re-increment snapshot counters to avoid double-counting.
            return

        for item in line_items:
            product_info = item.get("product", {})
            product_id = str(product_info.get("id", ""))
            if not product_id:
                continue

            # Normalize: strip GID prefix if present so we always match numeric IDs
            if product_id.startswith("gid://"):
                product_id = product_id.split("/")[-1]

            quantity = item.get("quantity", 1)
            unit_price = item.get("discountedPrice") or item.get("originalPrice") or "0"
            line_revenue = Decimal(str(unit_price)) * quantity

            updated = ProductSnapshot.objects.filter(
                shop=self.shop,
                shopify_product_id=product_id,
            ).update(
                purchase_count=models.F("purchase_count") + quantity,
                revenue=models.F("revenue") + line_revenue,
            )

            if updated:
                logger.debug(
                    f"Updated ProductSnapshot {product_id}: "
                    f"+{quantity} units, +${line_revenue} revenue"
                )
            else:
                logger.debug(
                    f"ProductSnapshot not found for product {product_id}, "
                    f"skipping snapshot update (product may not be synced yet)"
                )

    def update_customer_metrics(self, customer: "CustomerProfile"):
        """
        Recalculate customer metrics based on purchase history.
        Excludes cancelled and refunded orders.

        Args:
            customer: CustomerProfile instance
        """
        from store.models import CustomerPurchaseHistory

        # Only count valid purchases (not cancelled or refunded)
        purchases = customer.purchases.filter(is_cancelled=False, is_refunded=False)

        customer.total_orders = purchases.count()
        customer.total_spent = purchases.aggregate(total=Sum("order_total"))[
            "total"
        ] or Decimal("0")

        customer.average_order_value = (
            customer.total_spent / customer.total_orders
            if customer.total_orders > 0
            else Decimal("0")
        )

        # Get latest order
        latest = purchases.first()
        if latest:
            customer.last_order_date = latest.order_date
            customer.days_since_last_purchase = (
                timezone.now() - latest.order_date
            ).days

        # Get first order
        earliest = purchases.last()
        if earliest:
            customer.first_order_date = earliest.order_date
            days_active = (timezone.now() - earliest.order_date).days
            # Calculate orders per month
            customer.purchase_frequency = customer.total_orders / max(
                days_active / 30, 1
            )

        # Analyze discount sensitivity (exclude cancelled/refunded)
        discounted_orders = purchases.exclude(discount_amount=0).count()
        customer.discount_sensitivity = (
            discounted_orders / customer.total_orders
            if customer.total_orders > 0
            else 0.5
        )

        customer.save()
        logger.info(
            f"Updated metrics for {customer.email}: {customer.total_orders} orders, ${customer.total_spent} spent"
        )

    def calculate_customer_segment(self, customer: "CustomerProfile"):
        """
        Segment customer based on behavior patterns.

        Args:
            customer: CustomerProfile instance
        """
        old_segment = customer.customer_segment

        # VIP: High spend, frequent purchases
        if customer.total_spent > 1000 and customer.purchase_frequency > 2:
            customer.customer_segment = "vip"

        # Loyal: Regular purchases
        elif customer.total_orders >= 3 and customer.days_since_last_purchase < 60:
            customer.customer_segment = "loyal"

        # At Risk: Used to buy, but hasn't in a while
        elif customer.total_orders >= 2 and customer.days_since_last_purchase > 90:
            customer.customer_segment = "at_risk"

        # Churned: Long time no purchase
        elif customer.days_since_last_purchase > 180:
            customer.customer_segment = "churned"

        # One-time: Only one purchase
        elif customer.total_orders == 1 and customer.days_since_last_purchase > 30:
            customer.customer_segment = "one_time"

        # New: Recent first purchase
        else:
            customer.customer_segment = "new"

        customer.save()

        if old_segment != customer.customer_segment:
            logger.info(
                f"Customer {customer.email} moved from '{old_segment}' to '{customer.customer_segment}' segment"
            )

    def _update_customer_preferences(self, customer: "CustomerProfile"):
        """
        Update customer preferences based on purchase history.

        Args:
            customer: CustomerProfile instance
        """
        from django.db.models import Count

        # Get all purchases
        purchases = customer.purchases.all()

        # Aggregate categories
        all_categories = []
        all_prices = []

        for purchase in purchases:
            all_categories.extend(purchase.categories_purchased)
            for product in purchase.products_purchased:
                try:
                    price = float(product.get("price", 0))
                    all_prices.append(price)
                except (ValueError, TypeError):
                    continue

        # Find top 3 categories
        if all_categories:
            from collections import Counter

            category_counts = Counter(all_categories)
            customer.preferred_categories = [
                cat for cat, _ in category_counts.most_common(3)
            ]

        # Calculate preferred price range
        if all_prices:
            customer.preferred_price_range = {
                "min": min(all_prices),
                "max": max(all_prices),
                "avg": sum(all_prices) / len(all_prices),
            }

        customer.save()

    def get_recommended_products_for_customer(
        self, customer: "CustomerProfile"
    ) -> List[Dict]:
        """
        Get product recommendations based on purchase history using collaborative filtering.

        Strategy:
        1. Find similar customers (same segment, similar preferences)
        2. Get products they bought that this customer hasn't
        3. Rank by frequency and relevance

        Args:
            customer: CustomerProfile instance

        Returns:
            List of recommended product dictionaries with scores
        """
        from store.models import CustomerProfile, CustomerPurchaseHistory
        from collections import Counter

        # Get products customer has already bought
        purchased_products = set()
        for purchase in customer.purchases.all():
            for product in purchase.products_purchased:
                if product.get("id"):
                    purchased_products.add(product["id"])

        # Strategy 1: Collaborative Filtering - Find similar customers
        similar_customers = CustomerProfile.objects.filter(
            shop=self.shop, customer_segment=customer.customer_segment
        ).exclude(id=customer.id)[
            :20
        ]  # Top 20 similar customers

        # Strategy 2: Category-based recommendations
        # Get products from customer's preferred categories
        product_candidates = Counter()
        product_details = {}

        # Collect products from similar customers
        for similar_customer in similar_customers:
            for purchase in similar_customer.purchases.all()[:5]:  # Recent 5 purchases
                for product in purchase.products_purchased:
                    product_id = product.get("id")
                    if product_id and product_id not in purchased_products:
                        # Score based on frequency
                        product_candidates[product_id] += 1

                        # Store product details
                        if product_id not in product_details:
                            product_details[product_id] = {
                                "id": product_id,
                                "title": product.get("title", "Unknown"),
                                "price": product.get("price", 0),
                                "category": (
                                    purchase.categories_purchased[0]
                                    if purchase.categories_purchased
                                    else "General"
                                ),
                            }

        # Strategy 3: Boost products in customer's preferred categories
        for product_id, score in list(product_candidates.items()):
            if product_id in product_details:
                product_category = product_details[product_id]["category"]
                if product_category in customer.preferred_categories:
                    product_candidates[product_id] += 3  # Boost by 3

        # Strategy 4: Boost products in customer's price range
        if customer.preferred_price_range:
            avg_price = customer.preferred_price_range.get("avg", 0)
            price_tolerance = 0.3  # 30% tolerance

            for product_id in list(product_candidates.keys()):
                if product_id in product_details:
                    product_price = float(product_details[product_id].get("price", 0))
                    # If within price range, boost score
                    if (
                        avg_price * (1 - price_tolerance)
                        <= product_price
                        <= avg_price * (1 + price_tolerance)
                    ):
                        product_candidates[product_id] += 2

        # Get top 10 recommended products
        recommended_products = []
        for product_id, score in product_candidates.most_common(10):
            if product_id in product_details:
                product = product_details[product_id].copy()
                product["recommendation_score"] = score
                product["reason"] = self._get_recommendation_reason(
                    product, customer, score
                )
                recommended_products.append(product)

        logger.info(
            f"Generated {len(recommended_products)} product recommendations for {customer.email}"
        )

        return recommended_products[:5]  # Return top 5

    def _get_recommendation_reason(
        self, product: Dict, customer: "CustomerProfile", score: int
    ) -> str:
        """
        Generate a human-readable reason for the recommendation.

        Args:
            product: Product dictionary
            customer: CustomerProfile instance
            score: Recommendation score

        Returns:
            Reason string
        """
        reasons = []

        # Check if in preferred category
        if product.get("category") in customer.preferred_categories:
            reasons.append(f"matches your interest in {product['category']}")

        # Check if similar customers bought it
        if score >= 5:
            reasons.append("popular with similar customers")
        elif score >= 3:
            reasons.append("often bought by customers like you")

        # Check price range
        if customer.preferred_price_range:
            avg_price = customer.preferred_price_range.get("avg", 0)
            product_price = float(product.get("price", 0))
            if abs(product_price - avg_price) / max(avg_price, 1) <= 0.3:
                reasons.append("fits your typical budget")

        if not reasons:
            reasons.append("recommended based on your segment")

        return " • ".join(reasons).capitalize()

    def analyze_shop_customers(self) -> Dict:
        """
        Analyze all customers for the shop and return insights.

        Returns:
            Dictionary with customer insights
        """
        from store.models import CustomerProfile
        from django.db.models import Count, Sum, Avg

        customers = CustomerProfile.objects.filter(shop=self.shop)

        # Segment distribution
        segments = customers.values("customer_segment").annotate(
            count=Count("id"),
            total_revenue=Sum("total_spent"),
            avg_order_value=Avg("average_order_value"),
        )

        # At-risk customers count
        at_risk_count = customers.filter(customer_segment="at_risk").count()
        churned_count = customers.filter(customer_segment="churned").count()

        # VIP customers
        vip_customers = customers.filter(customer_segment="vip").order_by(
            "-total_spent"
        )[:10]

        insights = {
            "total_customers": customers.count(),
            "segments": list(segments),
            "at_risk_count": at_risk_count,
            "churned_count": churned_count,
            "vip_customers": [
                {
                    "email": c.email,
                    "total_spent": float(c.total_spent),
                    "total_orders": c.total_orders,
                }
                for c in vip_customers
            ],
        }

        return insights

    def get_cross_sell_recommendations(
        self, customer: "CustomerProfile", product_id: str
    ) -> List[Dict]:
        """
        Get products that are frequently bought together with the given product.
        "Customers who bought this also bought..."

        Args:
            customer: CustomerProfile instance
            product_id: Product ID to find cross-sells for

        Returns:
            List of recommended product dictionaries
        """
        from store.models import CustomerPurchaseHistory
        from collections import Counter

        # Find all purchases that include this product
        related_products = Counter()
        product_details = {}

        # Get all purchases in this shop that include the product
        purchases_with_product = CustomerPurchaseHistory.objects.filter(
            customer__shop=self.shop, products_purchased__contains=[{"id": product_id}]
        )[
            :50
        ]  # Limit to 50 most recent

        # Find what else was bought in those orders
        for purchase in purchases_with_product:
            for product in purchase.products_purchased:
                pid = product.get("id")
                if pid and pid != product_id:
                    related_products[pid] += 1
                    if pid not in product_details:
                        product_details[pid] = {
                            "id": pid,
                            "title": product.get("title", "Unknown"),
                            "price": product.get("price", 0),
                            "co_purchase_count": 0,
                        }
                    product_details[pid]["co_purchase_count"] += 1

        # Get customer's already purchased products
        purchased_products = set()
        for purchase in customer.purchases.all():
            for product in purchase.products_purchased:
                if product.get("id"):
                    purchased_products.add(product["id"])

        # Build recommendations (exclude already purchased)
        recommendations = []
        for product_id, count in related_products.most_common(5):
            if product_id not in purchased_products and product_id in product_details:
                product = product_details[product_id].copy()
                product["recommendation_score"] = count
                product["reason"] = f"Frequently bought together ({count} times)"
                recommendations.append(product)

        return recommendations

    def get_trending_products(
        self, customer: "CustomerProfile", days: int = 30
    ) -> List[Dict]:
        """
        Get trending products in customer's segment over the last N days.

        Args:
            customer: CustomerProfile instance
            days: Number of days to analyze (default 30)

        Returns:
            List of trending product dictionaries
        """
        from store.models import CustomerProfile, CustomerPurchaseHistory
        from django.utils import timezone
        from datetime import timedelta
        from collections import Counter

        cutoff_date = timezone.now() - timedelta(days=days)

        # Get purchases from similar customers in the time period
        similar_customers = CustomerProfile.objects.filter(
            shop=self.shop, customer_segment=customer.customer_segment
        )

        recent_purchases = CustomerPurchaseHistory.objects.filter(
            customer__in=similar_customers, order_date__gte=cutoff_date
        )

        # Count product frequencies
        trending_products = Counter()
        product_details = {}

        for purchase in recent_purchases:
            for product in purchase.products_purchased:
                pid = product.get("id")
                if pid:
                    trending_products[pid] += 1
                    if pid not in product_details:
                        product_details[pid] = {
                            "id": pid,
                            "title": product.get("title", "Unknown"),
                            "price": product.get("price", 0),
                            "purchase_count": 0,
                        }
                    product_details[pid]["purchase_count"] += 1

        # Get customer's already purchased products
        purchased_products = set()
        for purchase in customer.purchases.all():
            for product in purchase.products_purchased:
                if product.get("id"):
                    purchased_products.add(product["id"])

        # Build recommendations
        recommendations = []
        for product_id, count in trending_products.most_common(10):
            if product_id not in purchased_products and product_id in product_details:
                product = product_details[product_id].copy()
                product["recommendation_score"] = count
                product["reason"] = f"Trending in {customer.customer_segment} segment"
                recommendations.append(product)

        return recommendations[:5]

    def get_replenishment_recommendations(
        self, customer: "CustomerProfile"
    ) -> List[Dict]:
        """
        Recommend products customer bought before and might need to repurchase.
        Useful for consumables.

        Args:
            customer: CustomerProfile instance

        Returns:
            List of replenishment recommendations
        """
        from collections import Counter
        from django.utils import timezone

        # Analyze purchase history for repeat patterns
        product_purchase_dates = {}
        product_details = {}

        for purchase in customer.purchases.all().order_by("order_date"):
            for product in purchase.products_purchased:
                pid = product.get("id")
                if pid:
                    if pid not in product_purchase_dates:
                        product_purchase_dates[pid] = []
                        product_details[pid] = {
                            "id": pid,
                            "title": product.get("title", "Unknown"),
                            "price": product.get("price", 0),
                        }
                    product_purchase_dates[pid].append(purchase.order_date)

        recommendations = []

        # Find products bought multiple times
        for product_id, purchase_dates in product_purchase_dates.items():
            if len(purchase_dates) >= 2:  # Bought at least twice
                # Calculate average replenishment cycle
                intervals = []
                for i in range(1, len(purchase_dates)):
                    days_between = (purchase_dates[i] - purchase_dates[i - 1]).days
                    intervals.append(days_between)

                avg_interval = sum(intervals) / len(intervals)
                last_purchase = purchase_dates[-1]
                days_since_last = (timezone.now() - last_purchase).days

                # If it's been longer than avg interval, recommend
                if days_since_last >= avg_interval * 0.8:  # 80% of avg cycle
                    product = product_details[product_id].copy()
                    product["recommendation_score"] = int(
                        100 * days_since_last / avg_interval
                    )
                    product["reason"] = (
                        f"Time to reorder (usually every {int(avg_interval)} days)"
                    )
                    product["avg_replenishment_days"] = int(avg_interval)
                    product["days_since_last_purchase"] = days_since_last
                    recommendations.append(product)

        # Sort by score
        recommendations.sort(key=lambda x: x["recommendation_score"], reverse=True)

        return recommendations[:5]

    def get_customer_segments(self) -> Dict:
        """
        Get customer segments with metrics.

        Returns:
            Dictionary with segment data including avg_clv
        """
        from store.models import CustomerProfile
        from django.db.models import Count, Sum, Avg

        customers = CustomerProfile.objects.filter(shop=self.shop)

        # Get segment distribution
        segments = (
            customers.values("customer_segment")
            .annotate(
                customer_count=Count("id"),
                total_revenue=Sum("total_spent"),
                avg_clv=Avg(
                    "total_spent"
                ),  # avg_clv is average of total_spent per customer
                avg_order_value=Avg("average_order_value"),
                avg_orders=Avg("total_orders"),
            )
            .order_by("-total_revenue")
        )

        # Calculate total metrics
        total_customers = customers.count()
        total_revenue = customers.aggregate(Sum("total_spent"))["total_spent__sum"] or 0

        return {
            "summary": {
                "total_customers": total_customers,
                "total_revenue": float(total_revenue),
            },
            "segments": [
                {
                    "segment": seg["customer_segment"],
                    "customer_count": seg["customer_count"],
                    "total_revenue": float(seg["total_revenue"] or 0),
                    "avg_clv": float(seg["avg_clv"] or 0),
                    "avg_order_value": float(seg["avg_order_value"] or 0),
                    "percentage": (
                        round(seg["customer_count"] / total_customers * 100, 2)
                        if total_customers > 0
                        else 0
                    ),
                }
                for seg in segments
            ],
        }

    def analyze_retention(self) -> Dict:
        """
        Analyze customer retention metrics.

        Returns:
            Dictionary with retention data in summary key
        """
        from store.models import CustomerProfile
        from django.db.models import Count

        customers = CustomerProfile.objects.filter(shop=self.shop)
        total_customers = customers.count()

        # Repeat customers (2+ orders)
        repeat_customers = customers.filter(total_orders__gte=2).count()

        # Active customers (purchased in last 90 days)
        active_customers = customers.filter(days_since_last_purchase__lte=90).count()

        # Churned customers
        churned = customers.filter(customer_segment="churned").count()

        repeat_rate = (
            (repeat_customers / total_customers * 100) if total_customers > 0 else 0
        )
        retention_rate = (
            (active_customers / total_customers * 100) if total_customers > 0 else 0
        )
        churn_rate = (churned / total_customers * 100) if total_customers > 0 else 0

        # Average customer lifetime
        avg_lifetime = customers.filter(
            first_order_date__isnull=False, last_order_date__isnull=False
        ).aggregate(avg_days=Avg(F("last_order_date") - F("first_order_date")))[
            "avg_days"
        ]

        return {
            "summary": {
                "repeat_purchase_rate": round(repeat_rate, 2),
                "retention_rate": round(retention_rate, 2),
                "churn_rate": round(churn_rate, 2),
                "repeat_customers": repeat_customers,
                "total_customers": total_customers,
                "avg_customer_lifetime_days": avg_lifetime.days if avg_lifetime else 0,
            }
        }

    def calculate_clv(self) -> Dict:
        """
        Calculate Customer Lifetime Value by segment.

        Returns:
            Dictionary with CLV data by segment including summary
        """
        from store.models import CustomerProfile
        from django.db.models import Avg

        customers = CustomerProfile.objects.filter(shop=self.shop)
        total_customers = customers.count()

        segments = (
            customers.values("customer_segment")
            .annotate(
                avg_clv=Avg("total_spent"),
                avg_orders=Avg("total_orders"),
                avg_order_value=Avg("average_order_value"),
                customer_count=Count("id"),
            )
            .order_by("-avg_clv")
        )

        segment_list = [
            {
                "segment": seg["customer_segment"],
                "avg_clv": float(seg["avg_clv"] or 0),
                "avg_orders": float(seg["avg_orders"] or 0),
                "avg_order_value": float(seg["avg_order_value"] or 0),
                "customer_count": seg["customer_count"],
            }
            for seg in segments
        ]

        # Calculate overall average CLV
        avg_clv = customers.aggregate(Avg("total_spent"))["total_spent__avg"] or 0

        return {
            "summary": {
                "average_clv": float(avg_clv),
                "total_customers": total_customers,
            },
            "segments": segment_list,
        }

    def get_customer_personas(self) -> Dict:
        """
        Generate customer personas based on behavior.

        Returns:
            Dictionary with persona data - personas have segment and label keys
        """
        from store.models import CustomerProfile
        from django.db.models import Avg, Count

        personas = []

        # VIP Persona
        vip_customers = CustomerProfile.objects.filter(
            shop=self.shop, customer_segment="vip"
        )
        if vip_customers.exists():
            personas.append(
                {
                    "segment": "vip",
                    "label": "VIP",
                    "customer_count": vip_customers.count(),
                    "avg_total_spent": float(
                        vip_customers.aggregate(Avg("total_spent"))["total_spent__avg"]
                        or 0
                    ),
                    "avg_orders": float(
                        vip_customers.aggregate(Avg("total_orders"))[
                            "total_orders__avg"
                        ]
                        or 0
                    ),
                    "description": "High-value customers with frequent purchases",
                }
            )

        # Loyal Persona
        loyal_customers = CustomerProfile.objects.filter(
            shop=self.shop, customer_segment="loyal"
        )
        if loyal_customers.exists():
            personas.append(
                {
                    "segment": "loyal",
                    "label": "Loyal",
                    "customer_count": loyal_customers.count(),
                    "avg_total_spent": float(
                        loyal_customers.aggregate(Avg("total_spent"))[
                            "total_spent__avg"
                        ]
                        or 0
                    ),
                    "avg_orders": float(
                        loyal_customers.aggregate(Avg("total_orders"))[
                            "total_orders__avg"
                        ]
                        or 0
                    ),
                    "description": "Regular customers with consistent purchase patterns",
                }
            )

        # At-Risk Persona
        at_risk_customers = CustomerProfile.objects.filter(
            shop=self.shop, customer_segment="at_risk"
        )
        if at_risk_customers.exists():
            personas.append(
                {
                    "segment": "at_risk",
                    "label": "At Risk",
                    "customer_count": at_risk_customers.count(),
                    "avg_total_spent": float(
                        at_risk_customers.aggregate(Avg("total_spent"))[
                            "total_spent__avg"
                        ]
                        or 0
                    ),
                    "avg_days_since_purchase": float(
                        at_risk_customers.aggregate(Avg("days_since_last_purchase"))[
                            "days_since_last_purchase__avg"
                        ]
                        or 0
                    ),
                    "description": "Previously active customers who may churn",
                }
            )

        return {"personas": personas, "total_personas": len(personas)}
