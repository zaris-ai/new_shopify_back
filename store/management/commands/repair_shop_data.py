"""
Management command to repair corrupted analytics data for a specific shop,
including inactive shops with broken tokens.

This is the reviewer-safe repair path for Shopify App Store resubmission.
It supports exactly two proven production data-corruption scenarios:

  1. Timestamp-corrupted rows (D1): Orders whose order_date was set to the
     sync-run time (timezone.now() fallback) instead of their real Shopify
     timestamp.  The operator must supply the exact datetime window to match.

  2. Persisted test orders (D2/D4): Shopify test=True orders that were
     stored because the webhook transform did not propagate the `test` field.
     The operator must supply the exact Shopify order IDs to delete.

Both deletion modes are explicit — no heuristics, no broad sweeps.
Requires --shop-domain to scope every operation to one shop.
Requires --dry-run or explicit execution.

Usage:
    # Diagnose a shop (read-only, shows row summary)
    python manage.py repair_shop_data --shop-domain mdpsem-cn.myshopify.com --diagnose

    # Dry-run: delete timestamp-corrupted rows in an explicit datetime window
    python manage.py repair_shop_data --shop-domain mdpsem-cn.myshopify.com \\
        --delete-by-date-window "2026-03-08T02:00:00+00:00,2026-03-08T02:00:03+00:00" \\
        --dry-run

    # Execute: delete timestamp-corrupted rows
    python manage.py repair_shop_data --shop-domain mdpsem-cn.myshopify.com \\
        --delete-by-date-window "2026-03-08T02:00:00+00:00,2026-03-08T02:00:03+00:00"

    # Dry-run: delete known test orders by exact Shopify order ID
    python manage.py repair_shop_data --shop-domain nfym19-ex.myshopify.com \\
        --delete-order-ids 1059,1060,1061,1062,1063 --dry-run

    # Execute: delete known test orders
    python manage.py repair_shop_data --shop-domain nfym19-ex.myshopify.com \\
        --delete-order-ids 1059,1060,1061,1062,1063
"""

from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from dateutil import parser as dateutil_parser

from store.models import Shop, CustomerPurchaseHistory


class Command(BaseCommand):
    help = (
        "Repair corrupted analytics data for one specific shop (including "
        "inactive shops).  Supports explicit deletion by Shopify order ID or "
        "by exact datetime window.  Always use --dry-run first."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--shop-domain",
            type=str,
            required=True,
            help="Target shop domain (works for active AND inactive shops).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be deleted without making changes.",
        )
        parser.add_argument(
            "--diagnose",
            action="store_true",
            help="Print diagnostic summary for the shop and exit (read-only).",
        )
        parser.add_argument(
            "--delete-order-ids",
            type=str,
            default=None,
            help=(
                "Comma-separated Shopify order IDs to delete.  "
                "Example: --delete-order-ids 1059,1060,1061,1062,1063"
            ),
        )
        parser.add_argument(
            "--delete-by-date-window",
            type=str,
            default=None,
            help=(
                "Delete rows whose order_date falls within an explicit window.  "
                "Format: 'START_ISO,END_ISO' (inclusive on both ends).  "
                "Example: --delete-by-date-window "
                "'2026-03-08T02:00:00+00:00,2026-03-08T02:00:03+00:00'"
            ),
        )

    def handle(self, *args, **options):
        domain = options["shop_domain"]
        dry_run = options["dry_run"]
        diagnose = options["diagnose"]
        delete_ids_raw = options["delete_order_ids"]
        date_window_raw = options["delete_by_date_window"]

        prefix = "[DRY RUN] " if dry_run else ""

        # ── Locate shop (active OR inactive) ────────────────────
        try:
            shop = Shop.objects.get(shopify_domain=domain)
        except Shop.DoesNotExist:
            raise CommandError(f"No shop found for domain: {domain}")

        all_rows = CustomerPurchaseHistory.objects.filter(customer__shop=shop)
        total_rows = all_rows.count()

        self.stdout.write(self.style.NOTICE(
            f"\n{'=' * 60}\n"
            f"Shop: {shop.shopify_domain}\n"
            f"  is_active   = {shop.is_active}\n"
            f"  last_sync   = {shop.last_sync_at or 'None'}\n"
            f"  total rows  = {total_rows}\n"
            f"{'=' * 60}"
        ))

        # ── Diagnose-only mode ──────────────────────────────────
        if diagnose:
            self._print_diagnostics(shop, all_rows)
            return

        # ── Require at least one explicit action ────────────────
        if not delete_ids_raw and not date_window_raw:
            self._print_diagnostics(shop, all_rows)
            self.stdout.write(self.style.WARNING(
                "\nNo repair action specified.  Use --delete-order-ids or "
                "--delete-by-date-window.  Add --dry-run to preview first."
            ))
            return

        total_deleted = 0

        # ── Action 1: Delete by explicit Shopify order IDs ──────
        if delete_ids_raw:
            order_ids = [
                oid.strip() for oid in delete_ids_raw.split(",") if oid.strip()
            ]
            deleted = self._delete_by_order_ids(shop, order_ids, dry_run, prefix)
            total_deleted += deleted

        # ── Action 2: Delete by explicit datetime window ────────
        if date_window_raw:
            deleted = self._delete_by_date_window(
                shop, date_window_raw, dry_run, prefix,
            )
            total_deleted += deleted

        # ── Summary ─────────────────────────────────────────────
        remaining = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
        ).count()
        self.stdout.write(self.style.SUCCESS(
            f"\n{prefix}Total deleted: {total_deleted}  |  "
            f"Remaining rows: {remaining}"
        ))

    # ─── Diagnostics (read-only) ────────────────────────────────

    def _print_diagnostics(self, shop, all_rows):
        """Print a read-only diagnostic summary of the shop's data."""
        if not all_rows.exists():
            self.stdout.write("  No purchase history rows.")
            return

        # Duplicate shopify_order_id check
        dupes = (
            all_rows
            .values("shopify_order_id")
            .annotate(cnt=Count("id"))
            .filter(cnt__gt=1)
        )
        dupe_count = dupes.count()

        # Date range
        dates = all_rows.order_by("order_date").values_list("order_date", flat=True)
        date_list = list(dates)

        self.stdout.write(self.style.NOTICE("\n  Diagnostics:"))
        self.stdout.write(f"    Total rows:                {all_rows.count()}")
        self.stdout.write(f"    Distinct shopify_order_ids: "
                          f"{all_rows.values('shopify_order_id').distinct().count()}")
        self.stdout.write(f"    Duplicate shopify_order_ids:{dupe_count}")
        self.stdout.write(f"    Date range:                "
                          f"{date_list[0]} → {date_list[-1]}")

        # Show order_date distribution (truncated to the second) to help the
        # operator identify corruption clusters visually.
        truncated = [dt.replace(microsecond=0) for dt in date_list if dt]
        counter = Counter(truncated)
        clusters = [
            (ts, cnt) for ts, cnt in counter.most_common() if cnt >= 3
        ]
        if clusters:
            self.stdout.write(self.style.WARNING(
                f"\n    Timestamps with >= 3 rows sharing the same second:"
            ))
            for ts, cnt in clusters:
                self.stdout.write(f"       {ts}  ×{cnt}")
        else:
            self.stdout.write("    No suspicious timestamp clusters found.")

        # List all rows for manual inspection
        self.stdout.write(self.style.NOTICE("\n  All rows:"))
        for row in all_rows.order_by("order_date").select_related("customer"):
            self.stdout.write(
                f"    #{row.shopify_order_id}  "
                f"date={row.order_date}  "
                f"total=${row.order_total}  "
                f"customer={row.customer.shopify_customer_id}"
            )

    # ─── Delete by explicit order IDs ───────────────────────────

    def _delete_by_order_ids(self, shop, order_ids, dry_run, prefix):
        """Delete rows matching exact Shopify order IDs for this shop."""
        rows = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            shopify_order_id__in=order_ids,
        )
        found = rows.count()

        if found == 0:
            self.stdout.write(f"  No rows found for order IDs: {order_ids}")
            return 0

        self.stdout.write(self.style.WARNING(
            f"  {prefix}Matched {found} row(s) for order IDs: {order_ids}"
        ))

        # Show every row that will be deleted
        for row in rows.order_by("order_date").select_related("customer"):
            self.stdout.write(
                f"    → #{row.shopify_order_id}  "
                f"date={row.order_date}  "
                f"total=${row.order_total}  "
                f"customer={row.customer.shopify_customer_id}"
            )

        if not dry_run:
            deleted_count, _ = rows.delete()
            self.stdout.write(self.style.SUCCESS(
                f"  ✓ Deleted {deleted_count} row(s) by order ID."
            ))
            return deleted_count
        return found

    # ─── Delete by explicit datetime window ─────────────────────

    def _delete_by_date_window(self, shop, window_raw, dry_run, prefix):
        """
        Delete rows whose order_date falls within an explicit window.

        The window string must be 'START_ISO,END_ISO'.  Both endpoints are
        inclusive.  The operator must determine the window from production
        evidence before invoking this command.
        """
        parts = [p.strip() for p in window_raw.split(",")]
        if len(parts) != 2:
            raise CommandError(
                "--delete-by-date-window requires exactly two ISO timestamps "
                "separated by a comma.  Example: "
                "'2026-03-08T02:00:00+00:00,2026-03-08T02:00:03+00:00'"
            )

        try:
            window_start = dateutil_parser.isoparse(parts[0])
            window_end = dateutil_parser.isoparse(parts[1])
        except (ValueError, TypeError) as exc:
            raise CommandError(
                f"Could not parse datetime window: {exc}"
            )

        if window_start > window_end:
            raise CommandError(
                f"Window start ({window_start}) is after end ({window_end})."
            )

        rows = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            order_date__gte=window_start,
            order_date__lte=window_end,
        )
        found = rows.count()

        if found == 0:
            self.stdout.write(
                f"  No rows found in window [{window_start} → {window_end}]"
            )
            return 0

        self.stdout.write(self.style.WARNING(
            f"  {prefix}Matched {found} row(s) in window "
            f"[{window_start} → {window_end}]"
        ))

        # Show every row that will be deleted
        for row in rows.order_by("order_date").select_related("customer"):
            self.stdout.write(
                f"    → #{row.shopify_order_id}  "
                f"date={row.order_date}  "
                f"total=${row.order_total}  "
                f"customer={row.customer.shopify_customer_id}"
            )

        if not dry_run:
            deleted_count, _ = rows.delete()
            self.stdout.write(self.style.SUCCESS(
                f"  ✓ Deleted {deleted_count} row(s) in date window."
            ))
            return deleted_count
        return found
