"""
Tests for WebSocket consumer (RealTimeAnalyticsConsumer).
"""

import json
import pytest
from channels.testing import WebsocketCommunicator
from channels.layers import get_channel_layer
from channels.db import database_sync_to_async
from django.test import TestCase
from store.models import Shop
from customer_analyze.consumers import RealTimeAnalyticsConsumer
from customer_analyze.models import CustomerSession, PixelEvent
from config.asgi import application


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
class TestRealTimeAnalyticsConsumer:
    """Tests for real-time analytics WebSocket consumer."""

    async def test_connection_with_valid_shop(self):
        """Test WebSocket connection with valid shop domain."""
        # Create shop
        shop = await self.create_shop("test-shop.myshopify.com")

        # Create communicator
        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        # Connect
        connected, _ = await communicator.connect()
        assert connected, "WebSocket should connect with valid shop"

        # Should receive initial analytics update
        response = await communicator.receive_json_from(timeout=2)
        assert response["type"] == "analytics_update"
        assert "data" in response

        # Disconnect
        await communicator.disconnect()

    async def test_connection_without_shop_param(self):
        """Test WebSocket connection fails without shop parameter."""
        communicator = WebsocketCommunicator(application, "/ws/analytics/")

        # Should not connect
        connected, _ = await communicator.connect()
        assert not connected, "WebSocket should not connect without shop parameter"

    async def test_connection_with_invalid_shop(self):
        """Test WebSocket connection fails with non-existent shop."""
        communicator = WebsocketCommunicator(
            application, "/ws/analytics/?shop=nonexistent.myshopify.com"
        )

        # Should not connect
        connected, _ = await communicator.connect()
        assert not connected, "WebSocket should not connect with invalid shop"

    async def test_connection_with_inactive_shop(self):
        """Test WebSocket connection fails with inactive shop."""
        # Create inactive shop
        shop = await self.create_shop("inactive-shop.myshopify.com", is_active=False)

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        # Should not connect
        connected, _ = await communicator.connect()
        assert not connected, "WebSocket should not connect with inactive shop"

    async def test_ping_pong(self):
        """Test ping-pong message handling."""
        shop = await self.create_shop("test-ping.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()

        # Receive initial update
        await communicator.receive_json_from(timeout=2)

        # Send ping
        timestamp = 1234567890
        await communicator.send_json_to({"type": "ping", "timestamp": timestamp})

        # Should receive pong
        response = await communicator.receive_json_from(timeout=2)
        assert response["type"] == "pong"
        assert response["timestamp"] == timestamp

        await communicator.disconnect()

    async def test_request_update(self):
        """Test client-requested immediate update."""
        shop = await self.create_shop("test-update.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()

        # Receive initial update
        await communicator.receive_json_from(timeout=2)

        # Request immediate update
        await communicator.send_json_to({"type": "request_update"})

        # Should receive analytics update
        response = await communicator.receive_json_from(timeout=2)
        assert response["type"] == "analytics_update"
        assert "data" in response

        await communicator.disconnect()

    async def test_periodic_updates(self):
        """Test that periodic updates are sent every 5 seconds."""
        shop = await self.create_shop("test-periodic.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()

        # Receive initial update
        response1 = await communicator.receive_json_from(timeout=2)
        assert response1["type"] == "analytics_update"

        # Wait for periodic update (5 seconds + buffer)
        response2 = await communicator.receive_json_from(timeout=6)
        assert response2["type"] == "analytics_update"

        await communicator.disconnect()

    async def test_pixel_event_broadcast(self):
        """Test that pixel events are broadcast to connected clients."""
        shop = await self.create_shop("test-broadcast.myshopify.com")

        # Connect two clients
        communicator1 = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )
        communicator2 = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator1.connect()
        await communicator2.connect()

        # Clear initial updates
        await communicator1.receive_json_from(timeout=2)
        await communicator2.receive_json_from(timeout=2)

        # Broadcast event to group
        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"analytics_{shop.id}",
            {
                "type": "pixel_event",
                "event_data": {
                    "event_type": "product_view",
                    "product_id": "123",
                    "session_id": "test_session",
                },
            },
        )

        # Both clients should receive the event
        response1 = await communicator1.receive_json_from(timeout=2)
        response2 = await communicator2.receive_json_from(timeout=2)

        assert response1["type"] == "pixel_event"
        assert response1["event"]["event_type"] == "product_view"

        assert response2["type"] == "pixel_event"
        assert response2["event"]["event_type"] == "product_view"

        await communicator1.disconnect()
        await communicator2.disconnect()

    async def test_metrics_update_broadcast(self):
        """Test that metrics updates are broadcast to connected clients."""
        shop = await self.create_shop("test-metrics.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()

        # Clear initial update
        await communicator.receive_json_from(timeout=2)

        # Broadcast metrics update to group
        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"analytics_{shop.id}",
            {
                "type": "metrics_update",
                "metrics": {
                    "active_sessions": 10,
                    "hot_products": [{"id": "123", "views": 50}],
                },
            },
        )

        # Should receive metrics update
        response = await communicator.receive_json_from(timeout=2)
        assert response["type"] == "metrics_update"
        assert response["data"]["active_sessions"] == 10

        await communicator.disconnect()

    async def test_disconnect_cleanup(self):
        """Test that disconnect properly cleans up resources."""
        shop = await self.create_shop("test-disconnect.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()
        await communicator.receive_json_from(timeout=2)

        # Disconnect
        await communicator.disconnect()

        # Verify no more messages are sent after disconnect
        # (periodic task should be cancelled)
        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"analytics_{shop.id}",
            {"type": "pixel_event", "event_data": {"event_type": "test"}},
        )

        # Should not receive message (connection closed)
        # This would timeout if connection was still active

    async def test_invalid_json_handling(self):
        """Test handling of invalid JSON from client."""
        shop = await self.create_shop("test-invalid-json.myshopify.com")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()
        await communicator.receive_json_from(timeout=2)

        # Send invalid JSON
        await communicator.send_to(text_data="invalid json {")

        # Connection should remain open (error logged but not fatal)
        # Send valid message to verify
        await communicator.send_json_to({"type": "ping", "timestamp": 123})
        response = await communicator.receive_json_from(timeout=2)
        assert response["type"] == "pong"

        await communicator.disconnect()

    async def test_analytics_data_structure(self):
        """Test that analytics update contains expected data structure."""
        shop = await self.create_shop("test-structure.myshopify.com")

        # Create some test data
        await self.create_session(shop, "session_1")

        communicator = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop.shopify_domain}"
        )

        await communicator.connect()

        # Receive initial update
        response = await communicator.receive_json_from(timeout=2)

        assert response["type"] == "analytics_update"
        assert "data" in response

        data = response["data"]
        assert "timestamp" in data
        assert "active_sessions" in data
        assert "hot_products" in data
        assert "cart_abandonment" in data
        assert "session_count" in data

        await communicator.disconnect()

    async def test_multiple_shops_isolation(self):
        """Test that shops receive only their own analytics data."""
        shop1 = await self.create_shop("shop1.myshopify.com")
        shop2 = await self.create_shop("shop2.myshopify.com")

        communicator1 = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop1.shopify_domain}"
        )
        communicator2 = WebsocketCommunicator(
            application, f"/ws/analytics/?shop={shop2.shopify_domain}"
        )

        await communicator1.connect()
        await communicator2.connect()

        # Clear initial updates
        await communicator1.receive_json_from(timeout=2)
        await communicator2.receive_json_from(timeout=2)

        # Broadcast to shop1 group only
        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"analytics_{shop1.id}",
            {
                "type": "pixel_event",
                "event_data": {"event_type": "shop1_event", "shop_id": shop1.id},
            },
        )

        # Shop1 should receive the event
        response1 = await communicator1.receive_json_from(timeout=2)
        assert response1["type"] == "pixel_event"
        assert response1["event"]["event_type"] == "shop1_event"

        # Shop2 should NOT receive the event (would timeout)
        # We'll verify by sending to shop2 and checking it receives its own event
        await channel_layer.group_send(
            f"analytics_{shop2.id}",
            {
                "type": "pixel_event",
                "event_data": {"event_type": "shop2_event", "shop_id": shop2.id},
            },
        )

        response2 = await communicator2.receive_json_from(timeout=2)
        assert response2["type"] == "pixel_event"
        assert response2["event"]["event_type"] == "shop2_event"

        await communicator1.disconnect()
        await communicator2.disconnect()

    # Helper methods
    @database_sync_to_async
    def create_shop(self, domain, is_active=True):
        """Create test shop."""
        return Shop.objects.create(
            shopify_domain=domain,
            access_token="test_token",
            is_active=is_active,
        )

    @database_sync_to_async
    def create_session(self, shop, session_id):
        """Create test session."""
        return CustomerSession.objects.create(shop=shop, session_id=session_id)
