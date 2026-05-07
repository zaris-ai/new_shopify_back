"""
Pixel Tracking Service - Process real-time customer behavior events.
"""

from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django.db import models
from django.db.models import Count, Sum, Avg, F, Q
from collections import defaultdict, Counter
from typing import Dict, List, Optional
import logging

from customer_analyze.models import (
    CustomerSession,
    PixelEvent,
    ProductInteraction,
    RealTimeBundleRecommendation,
)
from customer_analyze.services.pixel_cache_service import PixelCacheService

logger = logging.getLogger(__name__)


class PixelTrackingService:
    """Process pixel events and generate real-time insights."""

    def __init__(self, shop):
        self.shop = shop
        self.cache_service = PixelCacheService(shop)

    def track_event(self, event_data: Dict) -> PixelEvent:
        """
        Process incoming pixel event.

        Args:
            event_data: {
                'session_id': 'abc123',
                'event_type': 'product_view',
                'customer_id': '12345' (optional),
                'customer_email': 'user@example.com' (optional),
                'product_id': '789',
                'product_title': 'Cool Product',
                'product_price': 29.99,
                ...
            }

        Returns:
            PixelEvent: Created event instance
        """
        session_id = event_data.get("session_id")
        event_type = event_data.get("event_type")

        # Get or create session
        session = self._get_or_create_session(session_id, event_data)

        # Create event with None for optional fields (not empty strings)
        event = PixelEvent.objects.create(
            session=session,
            event_type=event_type,
            product_id=event_data.get("product_id") or None,
            product_title=event_data.get("product_title") or None,
            product_price=event_data.get("product_price"),
            variant_id=event_data.get("variant_id") or None,
            collection_id=event_data.get("collection_id") or None,
            collection_title=event_data.get("collection_title") or None,
            search_query=event_data.get("search_query") or None,
            cart_total=event_data.get("cart_total"),
            cart_item_count=event_data.get("cart_item_count"),
            checkout_token=event_data.get("checkout_token") or None,
            order_id=event_data.get("order_id") or None,
            raw_data=event_data,
        )

        # Update session metrics
        self._update_session_metrics(session, event_data, event_type)

        # Update product interaction metrics
        if event_data.get("product_id"):
            self._update_product_interaction(event_data, event_type)

        logger.info(f"Tracked {event_type} for session {session_id[:8]}")
        return event

    def _get_or_create_session(
        self, session_id: str, event_data: Dict
    ) -> CustomerSession:
        """Get existing session or create new one."""
        # Mark old sessions as inactive (timeout after 30 minutes)
        timeout = timezone.now() - timedelta(minutes=30)
        CustomerSession.objects.filter(
            shop=self.shop,
            session_id=session_id,
            last_activity__lt=timeout,
            is_active=True,
        ).update(is_active=False)

        # Get or create current session
        session, created = CustomerSession.objects.get_or_create(
            shop=self.shop,
            session_id=session_id,
            is_active=True,
            defaults={
                "customer_id": event_data.get("customer_id") or None,
                "customer_email": event_data.get("customer_email") or None,
                "device_type": event_data.get("device_type") or "",
                "user_agent": event_data.get("user_agent") or "",
                "referrer": event_data.get("referrer") or "",
                "utm_source": event_data.get("utm_source") or "",
                "utm_campaign": event_data.get("utm_campaign") or "",
            },
        )

        if not created:
            # Update customer info if it becomes available
            if event_data.get("customer_id") and not session.customer_id:
                session.customer_id = event_data.get("customer_id")
                session.customer_email = event_data.get("customer_email")
                session.save(update_fields=["customer_id", "customer_email"])

        logger.info(
            f"Session {'created' if created else 'updated'}: "
            f"{session_id[:8]} for shop {self.shop.shopify_domain}"
        )

        return session

    def _update_session_metrics(
        self, session: CustomerSession, event_data: Dict, event_type: str
    ):
        """Update session-level metrics based on event."""
        if event_type == "page_view":
            session.page_views += 1

            # Track journey path
            current_url = event_data.get("url", "")
            if current_url:
                # Update last page's duration if exists
                if session.journey_path:
                    last_page = session.journey_path[-1]
                    last_timestamp = timezone.datetime.fromisoformat(
                        last_page["timestamp"]
                    )
                    duration = (timezone.now() - last_timestamp).total_seconds()
                    last_page["duration_seconds"] = int(duration)

                # Add new page to journey
                session.journey_path.append(
                    {
                        "url": current_url,
                        "timestamp": timezone.now().isoformat(),
                        "duration_seconds": 0,
                    }
                )

                # Calculate average time per page
                durations = [
                    p.get("duration_seconds", 0)
                    for p in session.journey_path
                    if p.get("duration_seconds", 0) > 0
                ]
                if durations:
                    session.avg_time_per_page = int(sum(durations) / len(durations))

        if event_type == "product_view" and event_data.get("product_id"):
            if event_data["product_id"] not in session.products_viewed:
                session.products_viewed.append(event_data["product_id"])

        if event_type in ["add_to_cart", "remove_from_cart"]:
            # Update cart state
            session.cart_items = event_data.get("cart_items", [])
            session.total_cart_value = Decimal(str(event_data.get("cart_total", 0)))

        if event_type == "search" and event_data.get("search_query"):
            if event_data["search_query"] not in session.search_queries:
                session.search_queries.append(event_data["search_query"])

        if event_type == "collection_view" and event_data.get("collection_id"):
            if event_data["collection_id"] not in session.collections_browsed:
                session.collections_browsed.append(event_data["collection_id"])

        # Update behavioral segment
        session.update_segment()

        session.save()

    def _update_product_interaction(self, event_data: Dict, event_type: str):
        """Update product-level interaction metrics."""
        product_id = event_data["product_id"]
        product_title = event_data.get("product_title", f"Product {product_id}")

        interaction, created = ProductInteraction.objects.get_or_create(
            shop=self.shop,
            product_id=product_id,
            defaults={"product_title": product_title},
        )

        if event_type == "product_view":
            interaction.view_count += 1
        elif event_type == "add_to_cart":
            interaction.add_to_cart_count += 1

        # Save counts first, then update metrics (rates)
        interaction.save(update_fields=["view_count", "add_to_cart_count"])
        interaction.update_metrics()

    def generate_bundle_recommendation(
        self, session_id: str, trigger_product_id: str
    ) -> Optional[RealTimeBundleRecommendation]:
        """
        Generate real-time bundle recommendation based on current session.

        Returns bundle of products to suggest alongside the trigger product.

        Args:
            session_id: Customer session ID
            trigger_product_id: Product that triggers the recommendation

        Returns:
            RealTimeBundleRecommendation or None if cannot generate
        """
        try:
            session = CustomerSession.objects.get(
                shop=self.shop, session_id=session_id, is_active=True
            )
        except CustomerSession.DoesNotExist:
            return None

        # Get trigger product interaction data
        try:
            trigger_interaction = ProductInteraction.objects.get(
                shop=self.shop, product_id=trigger_product_id
            )
        except ProductInteraction.DoesNotExist:
            logger.warning(f"No interaction data for product {trigger_product_id}")
            return None

        # Generate recommendations based on "frequently bought together"
        recommended_products = []
        total_bundle_value = Decimal("0")

        for item in trigger_interaction.frequently_bought_together[:3]:  # Top 3
            recommended_products.append(
                {
                    "product_id": item["product_id"],
                    "title": item["title"],
                    "price": item.get("price", 0),
                    "confidence_score": (
                        item["count"] / max(trigger_interaction.purchase_count, 1)
                    ),
                    "reason": f"Frequently bought together ({item['count']} times)",
                }
            )
            total_bundle_value += Decimal(str(item.get("price", 0)))

        if not recommended_products:
            # Fallback: use frequently viewed together
            for item in trigger_interaction.frequently_viewed_together[:3]:
                recommended_products.append(
                    {
                        "product_id": item["product_id"],
                        "title": item["title"],
                        "price": item.get("price", 0),
                        "confidence_score": 0.5,
                        "reason": "Customers also viewed this",
                    }
                )
                total_bundle_value += Decimal(str(item.get("price", 0)))

        if not recommended_products:
            return None

        # Calculate bundle discount (10-15% based on confidence)
        avg_confidence = sum(p["confidence_score"] for p in recommended_products) / len(
            recommended_products
        )
        bundle_discount = Decimal("10") if avg_confidence < 0.7 else Decimal("15")

        estimated_savings = total_bundle_value * (bundle_discount / Decimal("100"))

        # Create recommendation
        recommendation = RealTimeBundleRecommendation.objects.create(
            shop=self.shop,
            session=session,
            trigger_product_id=trigger_product_id,
            trigger_product_title=trigger_interaction.product_title,
            recommended_products=recommended_products,
            bundle_discount_percent=bundle_discount,
            estimated_bundle_value=total_bundle_value,
            estimated_savings=estimated_savings,
            confidence_score=avg_confidence,
            algorithm_used="frequently_bought_together",
        )

        logger.info(
            f"Generated bundle recommendation for {trigger_product_id} "
            f"in session {session_id[:8]}"
        )
        return recommendation

    def track_bundle_interaction(self, recommendation_id: int, action: str):
        """
        Track user interaction with bundle recommendation.

        Args:
            recommendation_id: ID of the recommendation
            action: 'shown', 'clicked', or 'accepted'
        """
        try:
            recommendation = RealTimeBundleRecommendation.objects.get(
                id=recommendation_id
            )
        except RealTimeBundleRecommendation.DoesNotExist:
            return

        if action == "shown":
            recommendation.was_shown = True
            recommendation.shown_at = timezone.now()
        elif action == "clicked":
            recommendation.was_clicked = True
        elif action == "accepted":
            recommendation.was_accepted = True
            recommendation.accepted_at = timezone.now()

        recommendation.save()

    def get_active_sessions(self, minutes: int = 30):
        """Get currently active browsing sessions (cached)."""
        return self.cache_service.get_active_sessions(minutes)

    def get_session_analytics(self, session_id: str) -> Dict:
        """Get detailed analytics for a specific session."""
        try:
            session = CustomerSession.objects.get(shop=self.shop, session_id=session_id)
        except CustomerSession.DoesNotExist:
            return {}

        events = session.events.all().order_by("-timestamp")

        current_duration = session.session_duration
        if session.is_active:
            current_duration = int(
                (timezone.now() - session.started_at).total_seconds()
            )

        return {
            "session_id": session.session_id,
            "customer_email": session.customer_email,
            "is_active": session.is_active,
            "started_at": session.started_at.isoformat(),
            "last_activity": session.last_activity.isoformat(),
            "duration": current_duration,
            "page_views": session.page_views,
            "products_viewed_count": len(session.products_viewed),
            "cart_items_count": len(session.cart_items),
            "cart_value": float(session.total_cart_value),
            "search_queries": session.search_queries,
            "device_type": session.device_type,
            "utm_source": session.utm_source,
            "customer_segment": session.customer_segment,
            "intent_score": session.intent_score,
            "events": [
                {
                    "type": e.event_type,
                    "timestamp": e.timestamp.isoformat(),
                    "product_title": e.product_title,
                    "product_id": e.product_id,
                }
                for e in events[:20]  # Last 20 events
            ],
        }

    def get_product_affinity_matrix(self, limit: int = 20) -> Dict:
        """
        Analyze which products are frequently viewed/purchased together.
        Returns affinity matrix for top products.

        Args:
            limit: Number of top products to analyze

        Returns:
            Dict with affinity matrix and metadata
        """
        # Get top products by interaction
        top_products = ProductInteraction.objects.filter(shop=self.shop).order_by(
            "-view_count"
        )[:limit]

        product_ids = [p.product_id for p in top_products]
        product_map = {p.product_id: p.product_title for p in top_products}

        # Build co-viewing matrix
        affinity_matrix = defaultdict(lambda: defaultdict(int))

        # Get sessions that viewed multiple products
        recent_sessions = CustomerSession.objects.filter(
            shop=self.shop, is_active=False
        ).order_by("-started_at")[
            :1000
        ]  # Last 1000 sessions

        for session in recent_sessions:
            viewed = [p for p in session.products_viewed if p in product_ids]
            # Create pairs
            for i, prod1 in enumerate(viewed):
                for prod2 in viewed[i + 1 :]:
                    affinity_matrix[prod1][prod2] += 1
                    affinity_matrix[prod2][prod1] += 1

        # Format for frontend
        matrix_data = []
        for prod1 in product_ids:
            row = {
                "product_id": prod1,
                "product_title": product_map[prod1],
                "relationships": {},
            }
            for prod2 in product_ids:
                if prod1 != prod2:
                    row["relationships"][prod2] = affinity_matrix[prod1][prod2]
            matrix_data.append(row)

        max_affinity = 1
        for row in matrix_data:
            if row["relationships"]:
                max_affinity = max(max_affinity, max(row["relationships"].values()))

        return {
            "products": product_ids,
            "product_titles": product_map,
            "affinity_matrix": matrix_data,
            "max_affinity": max_affinity,
        }

    def get_conversion_funnel(self, hours: int = 24) -> Dict:
        """
        Get detailed conversion funnel metrics.
        View → Add to Cart → Checkout Started → Checkout Completed

        Args:
            hours: Time range to analyze

        Returns:
            Dict with funnel stages and metrics
        """
        since = timezone.now() - timedelta(hours=hours)

        events = PixelEvent.objects.filter(
            session__shop=self.shop, timestamp__gte=since
        )

        # Count unique sessions at each stage
        product_views = (
            events.filter(event_type="product_view")
            .values("session")
            .distinct()
            .count()
        )

        add_to_cart = (
            events.filter(event_type="add_to_cart").values("session").distinct().count()
        )

        checkout_started = (
            events.filter(event_type="checkout_started")
            .values("session")
            .distinct()
            .count()
        )

        checkout_completed = (
            events.filter(event_type="checkout_completed")
            .values("session")
            .distinct()
            .count()
        )

        # Calculate conversion rates
        view_to_cart = (add_to_cart / product_views * 100) if product_views > 0 else 0
        cart_to_checkout = (
            (checkout_started / add_to_cart * 100) if add_to_cart > 0 else 0
        )
        checkout_to_purchase = (
            (checkout_completed / checkout_started * 100) if checkout_started > 0 else 0
        )
        overall_conversion = (
            (checkout_completed / product_views * 100) if product_views > 0 else 0
        )

        # Calculate average values at each stage
        avg_cart_value = (
            events.filter(event_type="add_to_cart", cart_total__isnull=False).aggregate(
                avg=Avg("cart_total")
            )["avg"]
            or 0
        )

        total_revenue = (
            events.filter(
                event_type="checkout_completed", cart_total__isnull=False
            ).aggregate(total=Sum("cart_total"))["total"]
            or 0
        )

        return {
            "funnel_stages": [
                {
                    "stage": "Product Views",
                    "count": product_views,
                    "conversion_rate": 100,
                    "dropoff_count": product_views - add_to_cart,
                    "dropoff_rate": 100 - view_to_cart,
                },
                {
                    "stage": "Add to Cart",
                    "count": add_to_cart,
                    "conversion_rate": view_to_cart,
                    "dropoff_count": add_to_cart - checkout_started,
                    "dropoff_rate": 100 - cart_to_checkout,
                    "avg_value": float(avg_cart_value),
                },
                {
                    "stage": "Checkout Started",
                    "count": checkout_started,
                    "conversion_rate": cart_to_checkout,
                    "dropoff_count": checkout_started - checkout_completed,
                    "dropoff_rate": 100 - checkout_to_purchase,
                },
                {
                    "stage": "Purchase Complete",
                    "count": checkout_completed,
                    "conversion_rate": checkout_to_purchase,
                    "dropoff_count": 0,
                    "dropoff_rate": 0,
                    "total_revenue": float(total_revenue),
                },
            ],
            "overall_conversion_rate": overall_conversion,
            "total_revenue": float(total_revenue),
            "timeframe_hours": hours,
        }

    def get_customer_journey_paths(self, min_sessions: int = 10) -> Dict:
        """
        Analyze common customer journey paths through the store.
        Returns most common navigation patterns.

        Args:
            min_sessions: Minimum sessions to analyze (not currently used)

        Returns:
            Dict with common paths and analysis
        """
        # Get recent completed sessions
        sessions = CustomerSession.objects.filter(
            shop=self.shop, is_active=False, page_views__gte=2  # At least 2 pages
        ).order_by("-started_at")[:500]

        # Extract journey paths (simplified to first 5 pages)
        paths = []
        for session in sessions:
            if session.journey_path:
                path = []
                for page in session.journey_path[:5]:  # First 5 pages
                    url = page.get("url", "")
                    # Simplify URL to page type
                    if "/products/" in url:
                        path.append("Product Page")
                    elif "/collections/" in url:
                        path.append("Collection")
                    elif "/cart" in url:
                        path.append("Cart")
                    elif "/checkout" in url:
                        path.append("Checkout")
                    elif url == "/" or not url:
                        path.append("Home")
                    else:
                        path.append("Other")

                if len(path) >= 2:
                    paths.append(" → ".join(path))

        # Count most common paths
        path_counts = Counter(paths)
        top_paths = path_counts.most_common(15)

        return {
            "common_paths": [
                {
                    "path": path,
                    "count": count,
                    "percentage": (count / len(paths) * 100) if paths else 0,
                }
                for path, count in top_paths
            ],
            "total_sessions_analyzed": len(sessions),
        }

    def get_live_segment_distribution(self) -> Dict:
        """Get real-time distribution of customer segments."""
        # Get active sessions segment distribution
        segments = (
            CustomerSession.objects.filter(shop=self.shop, is_active=True)
            .values("customer_segment")
            .annotate(count=Count("id"))
            .order_by("-count")
        )

        total = sum(s["count"] for s in segments)

        return {
            "total_active_customers": total,
            "segments": [
                {
                    "segment": s["customer_segment"],
                    "segment_label": dict(CustomerSession.SEGMENT_CHOICES).get(
                        s["customer_segment"], s["customer_segment"]
                    ),
                    "count": s["count"],
                    "percentage": (s["count"] / total * 100) if total > 0 else 0,
                }
                for s in segments
            ],
        }

    def analyze_cart_abandonment(self, hours: int = 24) -> Dict:
        """
        Analyze cart abandonment patterns (cached).

        Args:
            hours: Time range to analyze

        Returns:
            Dict with abandonment metrics and patterns
        """
        return self.cache_service.get_cart_abandonment(hours)

    def get_hot_products(self, hours: int = 1) -> List[Dict]:
        """
        Get products with highest recent activity (cached).

        Args:
            hours: Time range to analyze

        Returns:
            List of hot products with metrics
        """
        return self.cache_service.get_hot_products(hours)

    def invalidate_cache(self, pattern: Optional[str] = None):
        """
        Invalidate cached analytics data.

        Args:
            pattern: Specific cache pattern to invalidate, or None for all
        """
        self.cache_service.invalidate_cache(pattern)
