from django.core.management.base import BaseCommand

from config.mongo import get_db
from core.product_families import reorganize_product_families
from core.store import ensure_indexes


class Command(BaseCommand):
    help = (
        "Move specialty products (Cheddar, Flour 000, …) under family products "
        "(Cheese, Flour, …) and retarget recipe ingredients."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report planned changes without writing.",
        )

    def handle(self, *args, **options):
        db = get_db()
        ensure_indexes(db)
        summary = reorganize_product_families(db, dry_run=options["dry_run"])
        prefix = "Would " if summary["dry_run"] else ""
        self.stdout.write(
            f"{prefix}create families: {', '.join(summary['families_created']) or '—'}"
        )
        self.stdout.write(
            f"{prefix}update families: {', '.join(summary['families_updated']) or '—'}"
        )
        self.stdout.write(
            f"{prefix}create variants: {len(summary['variants_created'])}"
        )
        self.stdout.write(
            f"{prefix}migrate products: {', '.join(summary['products_migrated']) or '—'}"
        )
        self.stdout.write(f"{prefix}update recipes: {summary['recipes_updated']}")
        if not summary["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Product families reorganized."))
