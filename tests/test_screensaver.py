"""What the Pi's screensaver shows (decision 0084): the mode, and the bag in use."""

import pytest
from alembic import command
from sqlalchemy import Engine, inspect

from finjan.core.activity import ActivityAction, ActivitySource, Surface
from finjan.core.beans import BagDraft, BeanBagInvalidError, BeanBagNotFoundError
from finjan.core.errors import ProfileNotFoundError
from finjan.core.profiles import BROTHER
from finjan.core.screensaver import ScreensaverMode
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def test_it_starts_on_both_and_a_choice_is_for_everyone(seeded: SeededHub) -> None:
    hub = seeded.hub
    assert hub.idle_screen().screensaver is ScreensaverMode.BOTH
    hub.set_screensaver(ScreensaverMode.BAG, BROTHER, source=IPHONE)
    hub.set_screensaver(ScreensaverMode.EXAMPLES, source=IPHONE)
    assert hub.idle_screen().screensaver is ScreensaverMode.EXAMPLES
    with pytest.raises(ProfileNotFoundError):
        hub.set_screensaver(ScreensaverMode.BAG, "cousin", source=IPHONE)
    assert hub.idle_screen().screensaver is ScreensaverMode.EXAMPLES
    logged = [e.detail for e in hub.activity() if e.action is ActivityAction.SCREENSAVER_SET]
    assert "bag" in logged
    assert "examples" in logged


def test_a_bag_keeps_its_variety_and_process(seeded: SeededHub) -> None:
    hub = seeded.hub
    assert hub.idle_screen().bag is None
    draft = BagDraft("Guji", 250, variety=" Geisha ", process="  ")
    added = hub.add_bean_bag(draft, source=IPHONE)
    assert (added.variety, added.process) == ("Geisha", None)
    changed = hub.set_bag_coffee(added.id, None, " Washed ", source=IPHONE)
    assert (changed.variety, changed.process) == (None, "Washed")
    assert hub.idle_screen().bag == changed
    with pytest.raises(BeanBagInvalidError) as refused:
        hub.set_bag_coffee(added.id, "x" * 201, "y" * 201, source=IPHONE)
    assert [problem.field for problem in refused.value.problems] == ["variety", "process"]
    assert hub.bean_bag(added.id) == changed
    with pytest.raises(BeanBagNotFoundError):
        hub.set_bag_coffee(999, None, None, source=IPHONE)


def test_an_empty_bag_is_not_said_to_be_in_the_machine(seeded: SeededHub, engine: Engine) -> None:
    seeded.hub.add_bean_bag(BagDraft("Guji", 250), source=IPHONE)
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE bean_bags SET grams_left = 0")
    assert seeded.hub.idle_screen().bag is None


def test_migration_0046_goes_up_and_down(engine: Engine) -> None:
    def there() -> tuple[bool, bool]:
        found = inspect(engine)
        columns = {column["name"] for column in found.get_columns("bean_bags")}
        return "screensaver" in found.get_table_names(), {"variety", "process"} <= columns

    migrate(engine)
    assert there() == (True, True)
    config = alembic_config(engine)
    command.downgrade(config, "0045")
    assert there() == (False, False)
    command.upgrade(config, "head")
    assert there() == (True, True)
