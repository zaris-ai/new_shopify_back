"""
Customer analytics Celery tasks.
"""

from celery import shared_task
from django.utils import timezone
from datetime import timedelta
from store.models import Shop, CustomerProfile
from store.services.customer_behavior_service import CustomerBehaviorService
import logging

logger = logging.getLogger(__name__)


@shared_task(
    name="customer_analyze.tasks.customer_tasks.analyze_customer_segments",
    bind=True,
    max_retries=3,
)
def analyze_customer_segments(self):
    """
    Periodic task to analyze and update customer segments for all shops.

    Run daily to keep segmentation up-to-date.

    Returns:
        int: Total number of customers updated
    """
    logger.info("Starting customer segment analysis")

    shops = Shop.objects.filter(is_active=True)
    total_updated = 0

    for shop in shops:
        try:
            service = CustomerBehaviorService(shop)
            customers = CustomerProfile.objects.filter(shop=shop)

            updated_count = 0
            for customer in customers:
                # Update days since last purchase from purchase history
                last_purchase = customer.purchases.order_by("-order_date").first()
                if last_purchase:
                    customer.days_since_last_purchase = (
                        timezone.now().date() - last_purchase.order_date.date()
                    ).days
                    customer.save(update_fields=["days_since_last_purchase"])

                # Recalculate segment
                old_segment = customer.customer_segment
                service.calculate_customer_segment(customer)

                if old_segment != customer.customer_segment:
                    logger.debug(
                        f"Customer {customer.email} segment changed: "
                        f"{old_segment} → {customer.customer_segment}"
                    )

                updated_count += 1
                total_updated += 1

            logger.info(
                f"Updated segments for {updated_count} customers "
                f"in shop {shop.shopify_domain}"
            )

        except Exception as e:
            logger.error(
                f"Error analyzing customers for shop {shop.shopify_domain}: {e}",
                exc_info=True,
            )

    logger.info(
        f"Customer segment analysis completed. Updated {total_updated} customers"
    )
    return total_updated


@shared_task(
    name="customer_analyze.tasks.customer_tasks.identify_at_risk_customers",
    bind=True,
    max_retries=3,
)
def identify_at_risk_customers(self):
    """
    Identify customers who are at risk of churning.

    Finds customers who:
    - Have made 2+ orders (were active)
    - Haven't purchased in 60-90 days
    - Are currently marked as 'loyal' or 'vip'

    Run daily to catch customers before they churn.

    Returns:
        int: Number of at-risk customers identified
    """
    logger.info("Identifying at-risk customers")

    shops = Shop.objects.filter(is_active=True)
    at_risk_count = 0

    for shop in shops:
        try:
            # Find customers who haven't purchased in 60-90 days
            # but were previously active
            customers = CustomerProfile.objects.filter(
                shop=shop,
                total_orders__gte=2,
                days_since_last_purchase__gte=60,
                days_since_last_purchase__lt=90,
                customer_segment__in=["loyal", "vip"],  # They're still marked as active
            )

            service = CustomerBehaviorService(shop)
            shop_at_risk = 0

            for customer in customers:
                old_segment = customer.customer_segment

                # Update to at-risk
                service.calculate_customer_segment(customer)

                if customer.customer_segment == "at_risk":
                    shop_at_risk += 1
                    at_risk_count += 1
                    logger.info(
                        f"Customer {customer.email} moved from {old_segment} "
                        f"to at-risk segment"
                    )

            if shop_at_risk > 0:
                logger.info(
                    f"Identified {shop_at_risk} at-risk customers "
                    f"for shop {shop.shopify_domain}"
                )

        except Exception as e:
            logger.error(
                f"Error identifying at-risk customers for shop "
                f"{shop.shopify_domain}: {e}",
                exc_info=True,
            )

    logger.info(f"Identified {at_risk_count} at-risk customers across all shops")
    return at_risk_count


@shared_task(
    name="customer_analyze.tasks.customer_tasks.calculate_customer_lifetime_values",
    bind=True,
    max_retries=3,
)
def calculate_customer_lifetime_values(self):
    """
    Recalculate customer lifetime value predictions for all customers.

    Run weekly to update LTV predictions based on recent behavior.

    Returns:
        int: Number of customers updated
    """
    logger.info("Starting customer lifetime value calculation")

    shops = Shop.objects.filter(is_active=True)
    total_updated = 0

    for shop in shops:
        try:
            customers = CustomerProfile.objects.filter(
                shop=shop, total_orders__gte=1  # Only customers with at least one order
            )

            updated_count = 0
            for customer in customers:
                # LTV is automatically calculated via the property
                # Just trigger a save to log the update
                ltv = customer.lifetime_value

                if ltv > 0:
                    updated_count += 1
                    total_updated += 1

            logger.info(
                f"Calculated LTV for {updated_count} customers "
                f"in shop {shop.shopify_domain}"
            )

        except Exception as e:
            logger.error(
                f"Error calculating LTV for shop {shop.shopify_domain}: {e}",
                exc_info=True,
            )

    logger.info(f"LTV calculation completed for {total_updated} customers")
    return total_updated


@shared_task(
    name="customer_analyze.tasks.customer_tasks.cleanup_inactive_sessions",
    bind=True,
    max_retries=3,
)
def cleanup_inactive_sessions(self, hours: int = 24):
    """
    Mark inactive customer sessions as ended.

    Sessions are considered inactive if they haven't had activity
    in the specified number of hours.

    Args:
        hours: Hours of inactivity before marking session as ended (default: 24)

    Returns:
        int: Number of sessions marked as inactive
    """
    from customer_analyze.models import CustomerSession

    logger.info(f"Cleaning up sessions inactive for {hours}+ hours")

    cutoff = timezone.now() - timedelta(hours=hours)

    # Find active sessions past the timeout
    inactive_sessions = CustomerSession.objects.filter(
        is_active=True, last_activity__lt=cutoff
    )

    count = inactive_sessions.count()

    # Mark them as inactive
    for session in inactive_sessions:
        session.mark_inactive()

    logger.info(f"Marked {count} sessions as inactive")
    return count


@shared_task(
    name="customer_analyze.tasks.customer_tasks.aggregate_product_interactions",
    bind=True,
    max_retries=3,
)
def aggregate_product_interactions(self):
    """
    Aggregate product interaction metrics from pixel events.

    Updates ProductInteraction records with latest conversion rates
    and co-purchase patterns.

    Run hourly to keep product analytics up-to-date.

    Returns:
        int: Number of products updated
    """
    from customer_analyze.models import ProductInteraction

    logger.info("Aggregating product interaction metrics")

    shops = Shop.objects.filter(is_active=True)
    total_updated = 0

    for shop in shops:
        try:
            products = ProductInteraction.objects.filter(shop=shop)

            updated_count = 0
            for product in products:
                # Update conversion metrics
                product.update_metrics()
                updated_count += 1
                total_updated += 1

            logger.info(
                f"Updated metrics for {updated_count} products "
                f"in shop {shop.shopify_domain}"
            )

        except Exception as e:
            logger.error(
                f"Error aggregating product interactions for shop "
                f"{shop.shopify_domain}: {e}",
                exc_info=True,
            )

    logger.info(
        f"Product interaction aggregation completed for {total_updated} products"
    )
    return total_updated


@shared_task(
    name="customer_analyze.tasks.customer_tasks.update_bundle_recommendations",
    bind=True,
    max_retries=3,
)
def update_bundle_recommendations(self, hours: int = 24):
    """
    Update frequently bought together data for products.

    Analyzes recent orders to find co-purchase patterns.

    Args:
        hours: Hours to look back for analysis (default: 24)

    Returns:
        int: Number of products with updated recommendations
    """
    from customer_analyze.models import ProductInteraction
    from store.models import CustomerPurchaseHistory
    from collections import defaultdict

    logger.info(f"Updating bundle recommendations from last {hours} hours")

    shops = Shop.objects.filter(is_active=True)
    total_updated = 0

    for shop in shops:
        try:
            cutoff = timezone.now() - timedelta(hours=hours)

            # Get recent orders
            recent_orders = CustomerPurchaseHistory.objects.filter(
                customer__shop=shop, order_date__gte=cutoff
            )

            # Build co-purchase matrix
            product_pairs = defaultdict(lambda: defaultdict(int))

            for order in recent_orders:
                products = order.products_purchased
                product_ids = [p.get("id") for p in products if p.get("id")]

                # Count co-purchases
                for i, prod1 in enumerate(product_ids):
                    for prod2 in product_ids[i + 1 :]:
                        product_pairs[prod1][prod2] += 1
                        product_pairs[prod2][prod1] += 1

            # Update ProductInteraction records
            updated_count = 0
            for product_id, related_products in product_pairs.items():
                try:
                    product = ProductInteraction.objects.get(
                        shop=shop, product_id=str(product_id)
                    )

                    # Get top 5 frequently bought together
                    top_related = sorted(
                        related_products.items(), key=lambda x: x[1], reverse=True
                    )[:5]

                    # Update frequently bought together
                    bought_together = []
                    for related_id, count in top_related:
                        try:
                            related_product = ProductInteraction.objects.get(
                                shop=shop, product_id=str(related_id)
                            )
                            bought_together.append(
                                {
                                    "product_id": related_id,
                                    "title": related_product.product_title,
                                    "count": count,
                                }
                            )
                        except ProductInteraction.DoesNotExist:
                            continue

                    if bought_together:
                        product.frequently_bought_together = bought_together
                        product.save(update_fields=["frequently_bought_together"])
                        updated_count += 1

                except ProductInteraction.DoesNotExist:
                    continue

            total_updated += updated_count
            logger.info(
                f"Updated bundle recommendations for {updated_count} products "
                f"in shop {shop.shopify_domain}"
            )

        except Exception as e:
            logger.error(
                f"Error updating bundle recommendations for shop "
                f"{shop.shopify_domain}: {e}",
                exc_info=True,
            )

    logger.info(f"Bundle recommendation update completed for {total_updated} products")
    return total_updated
