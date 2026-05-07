"""
WebSocket consumers for real-time analytics.
"""

import json
import asyncio
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from store.models import Shop
from customer_analyze.services.pixel_cache_service import RealTimeAggregator
import logging

logger = logging.getLogger(__name__)


class RealTimeAnalyticsConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for real-time analytics updates.

    Sends updates to connected clients when new pixel events occur.
    """

    async def connect(self):
        """Accept WebSocket connection and join shop's analytics group"""

        # Get shop from query params
        shop_domain = (
            self.scope["query_string"].decode().split("shop=")[-1].split("&")[0]
        )

        if not shop_domain:
            await self.close()
            return

        # Get shop from database
        shop = await self.get_shop(shop_domain)

        if not shop:
            logger.warning(
                f"WebSocket connection rejected: shop {shop_domain} not found"
            )
            await self.close()
            return

        self.shop = shop
        self.shop_group_name = f"analytics_{shop.id}"

        # Join shop's analytics group
        await self.channel_layer.group_add(self.shop_group_name, self.channel_name)

        await self.accept()

        # Send initial data
        await self.send_analytics_update()

        # Start periodic updates (every 5 seconds)
        self.update_task = asyncio.create_task(self.periodic_updates())

        logger.info(f"WebSocket connected: {shop_domain} → {self.channel_name}")

    async def disconnect(self, close_code):
        """Remove from group on disconnect"""

        # Cancel periodic updates
        if hasattr(self, "update_task"):
            self.update_task.cancel()

        # Leave analytics group
        if hasattr(self, "shop_group_name"):
            await self.channel_layer.group_discard(
                self.shop_group_name, self.channel_name
            )

        logger.info(f"WebSocket disconnected: {self.channel_name}")

    async def receive(self, text_data):
        """Handle messages from WebSocket client"""

        try:
            data = json.loads(text_data)
            message_type = data.get("type")

            if message_type == "ping":
                # Respond to ping
                await self.send(
                    text_data=json.dumps(
                        {"type": "pong", "timestamp": data.get("timestamp")}
                    )
                )

            elif message_type == "request_update":
                # Client requesting immediate update
                await self.send_analytics_update()

        except json.JSONDecodeError:
            logger.error(f"Invalid JSON received: {text_data}")

    async def periodic_updates(self):
        """Send analytics updates every 5 seconds"""

        try:
            while True:
                await asyncio.sleep(5)
                await self.send_analytics_update()
        except asyncio.CancelledError:
            pass

    async def send_analytics_update(self):
        """Fetch and send current analytics data"""

        metrics = await self.get_metrics()

        await self.send(
            text_data=json.dumps({"type": "analytics_update", "data": metrics})
        )

    async def pixel_event(self, event):
        """
        Handle pixel event broadcast from channel layer.

        Called when a new pixel event occurs and is broadcast to the group.
        """

        # Send event notification to client
        await self.send(
            text_data=json.dumps({"type": "pixel_event", "event": event["event_data"]})
        )

    async def metrics_update(self, event):
        """
        Handle metrics update broadcast from channel layer.
        """

        await self.send(
            text_data=json.dumps({"type": "metrics_update", "data": event["metrics"]})
        )

    @database_sync_to_async
    def get_shop(self, shop_domain):
        """Get shop from database"""
        try:
            return Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            return None

    @database_sync_to_async
    def get_metrics(self):
        """Get aggregated metrics from cache"""
        aggregator = RealTimeAggregator(self.shop)
        return aggregator.aggregate_metrics()
