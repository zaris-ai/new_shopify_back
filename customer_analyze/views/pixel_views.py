"""
Real-time pixel tracking views.
Track customer behavior events from Shopify Web Pixel.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from store.authentication import ShopifyAuthentication, OptionalShopifyAuthentication
from store.permissions import IsShopActive
from store.models import Shop
from customer_analyze.services.pixel_tracking_service import PixelTrackingService
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

import logging

logger = logging.getLogger(__name__)


class TrackPixelEventView(APIView):
    """
    Receive and process pixel events from storefront.
    Broadcasts significant events to WebSocket clients.
    
    This endpoint is PUBLIC - accessible from customer browsers via Shopify Web Pixel.
    Only requires shop domain header, no access token needed.
    """

    authentication_classes = []  # No authentication required for public pixel tracking
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Track Pixel Event",
        description="Process real-time pixel events from Shopify storefront",
        request={
            'application/json': {
                'type': 'object',
                'properties': {
                    'session_id': {'type': 'string'},
                    'event_type': {'type': 'string'},
                    'customer_id': {'type': 'string'},
                    'customer_email': {'type': 'string'},
                    'product_id': {'type': 'string'},
                    'product_title': {'type': 'string'},
                    'product_price': {'type': 'number'},
                    'variant_id': {'type': 'string'},
                    'collection_id': {'type': 'string'},
                    'cart_total': {'type': 'number'},
                }
            }
        },
        tags=["Pixel Tracking"],
    )
    def post(self, request):
        """Track a pixel event from storefront."""
        # Get shop from header (public endpoint, no authentication)
        shop_domain = request.META.get('HTTP_X_SHOPIFY_SHOP_DOMAIN')
        
        if not shop_domain:
            return Response({
                'success': False,
                'error': 'Missing X-Shopify-Shop-Domain header'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            return Response({
                'success': False,
                'error': f'Shop {shop_domain} not found or inactive'
            }, status=status.HTTP_404_NOT_FOUND)
        
        service = PixelTrackingService(shop)

        try:
            event = service.track_event(request.data)

            # Broadcast event to WebSocket clients if significant
            event_type = event.event_type
            if event_type in ['add_to_cart', 'checkout_started', 'checkout_completed']:
                channel_layer = get_channel_layer()
                async_to_sync(channel_layer.group_send)(
                    f'analytics_{shop.id}',
                    {
                        'type': 'pixel_event',
                        'event_data': {
                            'event_type': event_type,
                            'product_title': event.product_title,
                            'timestamp': event.timestamp.isoformat(),
                            'cart_total': float(event.cart_total) if event.cart_total else None,
                        }
                    }
                )

            return Response({
                'success': True,
                'event_id': event.id,
                'event_type': event.event_type,
                'timestamp': event.timestamp.isoformat()
            }, status=status.HTTP_201_CREATED)

        except Exception as e:
            logger.error(f"Error tracking pixel event: {str(e)}", exc_info=True)
            return Response({
                'success': False,
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)


class BundleRecommendationView(APIView):
    """Get real-time bundle recommendation for current session.
    
    PUBLIC endpoint - accessible from customer browsers via Shopify Web Pixel.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Get Bundle Recommendation",
        description="Get AI-powered bundle recommendations based on session behavior",
        request={
            'application/json': {
                'type': 'object',
                'properties': {
                    'session_id': {'type': 'string', 'description': 'Customer session ID'},
                    'product_id': {'type': 'string', 'description': 'Product in cart or being viewed'},
                },
                'required': ['session_id', 'product_id']
            }
        },
        tags=["Pixel Tracking"],
    )
    def post(self, request):
        """Get bundle recommendation for session."""
        # Get shop from header (public endpoint)
        shop_domain = request.META.get('HTTP_X_SHOPIFY_SHOP_DOMAIN')
        
        if not shop_domain:
            return Response({
                'error': 'Missing X-Shopify-Shop-Domain header'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            return Response({
                'error': f'Shop {shop_domain} not found or inactive'
            }, status=status.HTTP_404_NOT_FOUND)
        
        service = PixelTrackingService(shop)

        session_id = request.data.get('session_id')
        product_id = request.data.get('product_id')

        if not session_id or not product_id:
            return Response({
                'error': 'session_id and product_id are required'
            }, status=status.HTTP_400_BAD_REQUEST)

        recommendation = service.generate_bundle_recommendation(session_id, product_id)

        if not recommendation:
            return Response({
                'has_recommendation': False,
                'message': 'No bundle recommendations available'
            })

        return Response({
            'has_recommendation': True,
            'recommendation': {
                'id': recommendation.id,
                'trigger_product': {
                    'id': recommendation.trigger_product_id,
                    'title': recommendation.trigger_product_title
                },
                'bundle_products': recommendation.recommended_products,
                'discount_percent': float(recommendation.bundle_discount_percent),
                'bundle_value': float(recommendation.estimated_bundle_value),
                'savings': float(recommendation.estimated_savings),
                'confidence_score': recommendation.confidence_score,
            }
        })


class BundleInteractionView(APIView):
    """Track interaction with bundle recommendation.
    
    PUBLIC endpoint - accessible from customer browsers via Shopify Web Pixel.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Track Bundle Interaction",
        description="Track user interactions with bundle recommendations",
        request={
            'application/json': {
                'type': 'object',
                'properties': {
                    'recommendation_id': {'type': 'integer'},
                    'action': {'type': 'string', 'enum': ['shown', 'clicked', 'accepted']},
                },
                'required': ['recommendation_id', 'action']
            }
        },
        tags=["Pixel Tracking"],
    )
    def post(self, request):
        """Track bundle interaction."""
        # Get shop from header (public endpoint)
        shop_domain = request.META.get('HTTP_X_SHOPIFY_SHOP_DOMAIN')
        
        if not shop_domain:
            return Response({
                'success': False,
                'error': 'Missing X-Shopify-Shop-Domain header'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            return Response({
                'success': False,
                'error': f'Shop {shop_domain} not found or inactive'
            }, status=status.HTTP_404_NOT_FOUND)
        
        service = PixelTrackingService(shop)

        recommendation_id = request.data.get('recommendation_id')
        action = request.data.get('action')

        if not recommendation_id or action not in ['shown', 'clicked', 'accepted']:
            return Response({
                'error': 'Valid recommendation_id and action required'
            }, status=status.HTTP_400_BAD_REQUEST)

        service.track_bundle_interaction(recommendation_id, action)

        return Response({'success': True})


class ActiveSessionsView(APIView):
    """Get currently active browsing sessions."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Active Sessions",
        description="Retrieve currently active customer browsing sessions",
        parameters=[
            OpenApiParameter(
                name="minutes",
                type=OpenApiTypes.INT,
                description="Time window in minutes (default: 30)",
                required=False,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get active sessions."""
        shop = request.user
        service = PixelTrackingService(shop)

        minutes = int(request.GET.get('minutes', 30))
        result = service.get_active_sessions(minutes)

        # Service returns a dict with 'count' and 'sessions' already formatted
        return Response(result)


class HotProductsView(APIView):
    """Get trending products in the last hour."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Hot Products",
        description="Get trending products based on recent activity",
        parameters=[
            OpenApiParameter(
                name="hours",
                type=OpenApiTypes.INT,
                description="Time window in hours (default: 1)",
                required=False,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get hot products."""
        shop = request.user
        service = PixelTrackingService(shop)

        hours = int(request.GET.get('hours', 1))
        products = service.get_hot_products(hours)

        return Response({
            'products': products,
            'timeframe_hours': hours
        })


class CartAbandonmentAnalyticsView(APIView):
    """Get cart abandonment analytics."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Cart Abandonment Analytics",
        description="Analyze cart abandonment patterns and metrics",
        parameters=[
            OpenApiParameter(
                name="hours",
                type=OpenApiTypes.INT,
                description="Time window in hours (default: 24)",
                required=False,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get cart abandonment analytics."""
        shop = request.user
        service = PixelTrackingService(shop)

        hours = int(request.GET.get('hours', 24))
        analytics = service.analyze_cart_abandonment(hours)

        return Response(analytics)


class SessionAnalyticsView(APIView):
    """Get detailed analytics for a specific session."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Session Analytics",
        description="Get detailed analytics for a specific customer session",
        parameters=[
            OpenApiParameter(
                name="session_id",
                type=OpenApiTypes.STR,
                description="Session ID to analyze",
                required=True,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get session analytics."""
        shop = request.user
        service = PixelTrackingService(shop)

        session_id = request.GET.get('session_id')
        if not session_id:
            return Response({
                'error': 'session_id required'
            }, status=status.HTTP_400_BAD_REQUEST)

        analytics = service.get_session_analytics(session_id)

        if not analytics:
            return Response({
                'error': 'Session not found'
            }, status=status.HTTP_404_NOT_FOUND)

        return Response(analytics)


class ProductAffinityMatrixView(APIView):
    """Get product affinity matrix showing which products are viewed together."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Product Affinity Matrix",
        description="Analyze which products are frequently viewed together",
        parameters=[
            OpenApiParameter(
                name="limit",
                type=OpenApiTypes.INT,
                description="Maximum number of products to analyze (default: 20)",
                required=False,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get product affinity matrix."""
        shop = request.user
        service = PixelTrackingService(shop)

        limit = int(request.GET.get('limit', 20))
        matrix = service.get_product_affinity_matrix(limit)

        return Response(matrix)


class ConversionFunnelView(APIView):
    """Get detailed conversion funnel metrics."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Conversion Funnel",
        description="Analyze conversion funnel from page view to purchase",
        parameters=[
            OpenApiParameter(
                name="hours",
                type=OpenApiTypes.INT,
                description="Time window in hours (default: 24)",
                required=False,
            ),
        ],
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get conversion funnel."""
        shop = request.user
        service = PixelTrackingService(shop)

        hours = int(request.GET.get('hours', 24))
        funnel = service.get_conversion_funnel(hours)

        return Response(funnel)


class CustomerJourneyPathsView(APIView):
    """Get common customer journey paths through the store."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Customer Journey Paths",
        description="Analyze common navigation paths through the store",
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get customer journey paths."""
        shop = request.user
        service = PixelTrackingService(shop)

        paths = service.get_customer_journey_paths()

        return Response(paths)


class LiveSegmentDistributionView(APIView):
    """Get real-time customer segment distribution."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Live Segment Distribution",
        description="Get real-time distribution of active customers by segment",
        tags=["Pixel Tracking"],
    )
    def get(self, request):
        """Get live segment distribution."""
        shop = request.user
        service = PixelTrackingService(shop)

        distribution = service.get_live_segment_distribution()

        return Response(distribution)
