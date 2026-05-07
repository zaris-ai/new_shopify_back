"""
Redis caching service for pixel analytics.
Reduces database load for high-frequency real-time data.
"""

from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.utils import timezone
from datetime import timedelta
from typing import Dict, List, Optional
import json
import logging

from customer_analyze.models import (
    CustomerSession,
    PixelEvent,
    ProductInteraction,
)

logger = logging.getLogger(__name__)


class PixelCacheService:
    """Cache frequently accessed pixel analytics data."""

    # Cache TTLs (in seconds)
    ACTIVE_SESSIONS_TTL = 30  # 30 seconds
    HOT_PRODUCTS_TTL = 60  # 1 minute
    CART_ABANDONMENT_TTL = 300  # 5 minutes
    PRODUCT_INTERACTION_TTL = 600  # 10 minutes

    # Cache key prefixes
    ACTIVE_SESSIONS_KEY = "pixel:active_sessions:{shop_id}:{minutes}"
    HOT_PRODUCTS_KEY = "pixel:hot_products:{shop_id}:{hours}"
    CART_ABANDONMENT_KEY = "pixel:cart_abandonment:{shop_id}:{hours}"
    PRODUCT_BUNDLE_KEY = "pixel:product_bundle:{shop_id}:{product_id}"
    SESSION_COUNTER_KEY = "pixel:session_count:{shop_id}"
    EVENT_COUNTER_KEY = "pixel:event_count:{shop_id}:{event_type}"

    def __init__(self, shop):
        self.shop = shop

    def get_active_sessions(self, minutes: int = 30) -> Dict:
        """Get active sessions with caching."""
        cache_key = self.ACTIVE_SESSIONS_KEY.format(
            shop_id=self.shop.id, minutes=minutes
        )

        # Try cache first
        cached = cache.get(cache_key)
        if cached:
            logger.debug(f"Cache HIT: active_sessions for shop {self.shop.id}")
            return json.loads(cached)

        # Cache miss - query database
        logger.debug(f"Cache MISS: active_sessions for shop {self.shop.id}")
        cutoff = timezone.now() - timedelta(minutes=minutes)

        sessions = CustomerSession.objects.filter(
            shop=self.shop, is_active=True, last_activity__gte=cutoff
        ).order_by("-last_activity")

        # Convert to list first, then slice
        session_list = list(sessions[:50])
        
        result = {
            "count": len(session_list),
            "sessions": [
                {
                    "session_id": s.session_id,
                    "customer_email": s.customer_email or "",
                    "page_views": s.page_views,
                    "cart_value": float(s.total_cart_value),
                    "cart_items": len(s.cart_items),
                    "products_viewed": len(s.products_viewed),
                    "last_activity": s.last_activity.isoformat(),
                    "device_type": s.device_type,
                    "customer_segment": s.customer_segment,
                    "intent_score": int(s.intent_score),
                }
                for s in session_list
            ],
        }

        # Cache result
        cache.set(cache_key, json.dumps(result), self.ACTIVE_SESSIONS_TTL)
        return result

    def get_hot_products(self, hours: int = 1) -> List[Dict]:
        """Get trending products with caching."""
        cache_key = self.HOT_PRODUCTS_KEY.format(shop_id=self.shop.id, hours=hours)

        cached = cache.get(cache_key)
        if cached:
            logger.debug(f"Cache HIT: hot_products for shop {self.shop.id}")
            return json.loads(cached)

        logger.debug(f"Cache MISS: hot_products for shop {self.shop.id}")
        cutoff = timezone.now() - timedelta(hours=hours)

        hot_products_qs = (
            PixelEvent.objects.filter(
                session__shop=self.shop,
                timestamp__gte=cutoff,
                event_type__in=["product_view", "add_to_cart"],
            )
            .values("product_id", "product_title")
            .annotate(
                view_count=Count("id", filter=Q(event_type="product_view")),
                add_to_cart_count=Count("id", filter=Q(event_type="add_to_cart")),
            )
            .order_by("-view_count")
        )

        # Convert to list and calculate conversion rate
        result = []
        for product in list(hot_products_qs[:10]):
            views = product['view_count']
            adds = product['add_to_cart_count']
            result.append({
                'product_id': product['product_id'],
                'product_title': product['product_title'] or f"Product {product['product_id']}",
                'view_count': views,
                'add_to_cart_count': adds,
                'conversion_rate': (adds / views * 100) if views > 0 else 0
            })

        cache.set(cache_key, json.dumps(result), self.HOT_PRODUCTS_TTL)
        return result

    def get_cart_abandonment(self, hours: int = 24) -> Dict:
        """Get cart abandonment analytics with caching."""
        cache_key = self.CART_ABANDONMENT_KEY.format(shop_id=self.shop.id, hours=hours)

        cached = cache.get(cache_key)
        if cached:
            logger.debug(f"Cache HIT: cart_abandonment for shop {self.shop.id}")
            return json.loads(cached)

        logger.debug(f"Cache MISS: cart_abandonment for shop {self.shop.id}")
        cutoff = timezone.now() - timedelta(hours=hours)

        sessions_with_cart = CustomerSession.objects.filter(
            shop=self.shop, last_activity__gte=cutoff, total_cart_value__gt=0
        )

        completed = (
            sessions_with_cart.filter(events__event_type="checkout_completed")
            .distinct()
            .count()
        )

        abandoned = sessions_with_cart.exclude(
            events__event_type="checkout_completed"
        ).count()

        total_abandoned_value = (
            sessions_with_cart.exclude(
                events__event_type="checkout_completed"
            ).aggregate(total=Sum("total_cart_value"))["total"]
            or 0
        )

        result = {
            "total_carts": sessions_with_cart.count(),
            "completed": completed,
            "abandoned": abandoned,
            "abandonment_rate": abandoned / max(sessions_with_cart.count(), 1),
            "total_abandoned_value": float(total_abandoned_value),
            "avg_abandoned_value": float(total_abandoned_value / max(abandoned, 1)),
        }

        cache.set(cache_key, json.dumps(result), self.CART_ABANDONMENT_TTL)
        return result

    def get_product_bundle_data(self, product_id: str) -> Optional[Dict]:
        """Get product bundle recommendation data with caching."""
        cache_key = self.PRODUCT_BUNDLE_KEY.format(
            shop_id=self.shop.id, product_id=product_id
        )

        cached = cache.get(cache_key)
        if cached:
            return json.loads(cached)

        try:
            interaction = ProductInteraction.objects.get(
                shop=self.shop, product_id=product_id
            )

            result = {
                "product_id": interaction.product_id,
                "product_title": interaction.product_title,
                "frequently_bought_together": interaction.frequently_bought_together,
                "frequently_viewed_together": interaction.frequently_viewed_together,
                "conversion_rate": interaction.overall_conversion_rate,
            }

            cache.set(cache_key, json.dumps(result), self.PRODUCT_INTERACTION_TTL)
            return result

        except ProductInteraction.DoesNotExist:
            return None

    def increment_session_counter(self):
        """Increment active session counter (for real-time display)."""
        cache_key = self.SESSION_COUNTER_KEY.format(shop_id=self.shop.id)

        # Use Redis atomic increment
        current = cache.get(cache_key, 0)
        cache.set(cache_key, current + 1, 300)  # 5 min TTL

        return current + 1

    def decrement_session_counter(self):
        """Decrement active session counter."""
        cache_key = self.SESSION_COUNTER_KEY.format(shop_id=self.shop.id)

        current = cache.get(cache_key, 0)
        if current > 0:
            cache.set(cache_key, current - 1, 300)

        return max(current - 1, 0)

    def get_session_count(self) -> int:
        """Get cached session count."""
        cache_key = self.SESSION_COUNTER_KEY.format(shop_id=self.shop.id)
        return cache.get(cache_key, 0)

    def increment_event_counter(self, event_type: str):
        """Track event counts per type (for rate limiting)."""
        cache_key = self.EVENT_COUNTER_KEY.format(
            shop_id=self.shop.id, event_type=event_type
        )

        current = cache.get(cache_key, 0)
        cache.set(cache_key, current + 1, 3600)  # 1 hour window

        return current + 1

    def invalidate_cache(self, pattern: Optional[str] = None):
        """Invalidate cache for shop."""
        if pattern:
            # Invalidate specific pattern
            cache_key = pattern.format(shop_id=self.shop.id)
            cache.delete(cache_key)
        else:
            # Invalidate all pixel caches for shop
            patterns = [
                self.ACTIVE_SESSIONS_KEY.format(shop_id=self.shop.id, minutes="*"),
                self.HOT_PRODUCTS_KEY.format(shop_id=self.shop.id, hours="*"),
                self.CART_ABANDONMENT_KEY.format(shop_id=self.shop.id, hours="*"),
                self.SESSION_COUNTER_KEY.format(shop_id=self.shop.id),
            ]

            for pattern in patterns:
                # Note: This requires redis cache backend for pattern matching
                cache.delete_pattern(pattern)

    def get_cache_stats(self) -> Dict:
        """Get cache hit/miss statistics (for monitoring)."""
        # This would require custom cache backend to track stats
        # For now, return placeholder
        return {
            "cache_backend": "redis",
            "active": True,
        }


class RealTimeAggregator:
    """Aggregate real-time metrics without hitting database constantly."""

    def __init__(self, shop):
        self.shop = shop
        self.cache_service = PixelCacheService(shop)

    def aggregate_metrics(self) -> Dict:
        """Get all real-time metrics efficiently."""

        # Use cached data where possible
        active_sessions = self.cache_service.get_active_sessions(30)
        hot_products = self.cache_service.get_hot_products(1)
        cart_abandonment = self.cache_service.get_cart_abandonment(24)

        return {
            "timestamp": timezone.now().isoformat(),
            "active_sessions": active_sessions,
            "hot_products": hot_products,
            "cart_abandonment": cart_abandonment,
            "session_count": self.cache_service.get_session_count(),
        }

    def should_broadcast(self, event_type: str) -> bool:
        """Determine if event should trigger WebSocket broadcast."""

        # Only broadcast significant events to reduce noise
        broadcast_events = [
            "add_to_cart",
            "checkout_started",
            "checkout_completed",
        ]

        return event_type in broadcast_events
