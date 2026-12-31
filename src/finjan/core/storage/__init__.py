"""Local database: SQLite with Alembic migrations.

See ``docs/decisions/0004-local-database-sqlite.md`` for the choice.
"""

# Every table module (activity_tables, backup_tables, bean_tables, blind_test_tables, brew_tables,
# care_tables, dial_in_tables, guest_tables, phone_tables, profile_tables, rating_tables,
# recipe_tables, request_tables, restore_tables, screensaver_tables, supply_tables, tank_tables,
# taste_tables and water_tables) is imported here, so Base.metadata is complete for the
# migrations and their check.
from finjan.core.storage.activity_tables import ActivityRow
from finjan.core.storage.backup_tables import BackupRunRow
from finjan.core.storage.bean_tables import BeanBagRow, BeanDrawRow, BeanStockRow
from finjan.core.storage.blind_test_tables import BlindTestRow
from finjan.core.storage.brew_tables import IS_A_CUP, RINSE_PREFIX, BrewRow
from finjan.core.storage.care_tables import CareTaskRow
from finjan.core.storage.database import (
    Base,
    create_db_engine,
    current_revision,
    default_database_path,
    head_revision,
    migrate,
)
from finjan.core.storage.dial_in_tables import DialInRow
from finjan.core.storage.guest_tables import GuestMenuRow
from finjan.core.storage.phone_tables import PhoneRow, PhoneSignInCodeRow
from finjan.core.storage.profile_tables import ProfileFavouriteRow, ProfileRow
from finjan.core.storage.rating_tables import CupRatingRow, CupTasteRow
from finjan.core.storage.recipe_tables import (
    MadeRecipeRow,
    MadeRecipeVersionRow,
    RecipeSyncRunRow,
    SyncedRecipeRow,
)
from finjan.core.storage.request_tables import BrewRequestKeyRow
from finjan.core.storage.restore_tables import RestoreRunRow
from finjan.core.storage.screensaver_tables import ScreensaverRow
from finjan.core.storage.supply_tables import SupplyRow
from finjan.core.storage.tank_tables import TankRow
from finjan.core.storage.taste_tables import TasteNoteRow
from finjan.core.storage.trace_tables import BrewTraceRow
from finjan.core.storage.water_tables import BrewWaterRow, WaterRow

__all__ = [
    "IS_A_CUP",
    "RINSE_PREFIX",
    "ActivityRow",
    "BackupRunRow",
    "Base",
    "BeanBagRow",
    "BeanDrawRow",
    "BeanStockRow",
    "BlindTestRow",
    "BrewRequestKeyRow",
    "BrewRow",
    "BrewTraceRow",
    "BrewWaterRow",
    "CareTaskRow",
    "CupRatingRow",
    "CupTasteRow",
    "DialInRow",
    "GuestMenuRow",
    "MadeRecipeRow",
    "MadeRecipeVersionRow",
    "PhoneRow",
    "PhoneSignInCodeRow",
    "ProfileFavouriteRow",
    "ProfileRow",
    "RecipeSyncRunRow",
    "RestoreRunRow",
    "ScreensaverRow",
    "SupplyRow",
    "SyncedRecipeRow",
    "TankRow",
    "TasteNoteRow",
    "WaterRow",
    "create_db_engine",
    "current_revision",
    "default_database_path",
    "head_revision",
    "migrate",
]
