"""How a cup tasted, in up to four scores (#178, decision 0064). Every value is fake."""

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.activity import DONE, ActivityAction, list_activity
from finjan.core.brewing import BrewStatus
from finjan.core.errors import (
    BrewNotRateableError,
    NotYourBrewError,
    ProfileKeepsNothingError,
    RatingOutOfRangeError,
)
from finjan.core.hub import Hub
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.ratings import CupTaste
from finjan.core.ratings.taste import RECENT_CUPS
from finjan.core.storage import CupTasteRow
from tests.fake_hub import PI
from tests.test_cup_ratings import IPHONE, a_brew, db, hub

__all__ = ["db", "hub"]  # the fixtures

SOME = CupTaste(sweetness=4, body=2)


def rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(CupTasteRow)) or 0


def test_only_the_chosen_scores_are_kept_and_can_be_changed_or_removed(
    hub: Hub, db: Engine
) -> None:
    brew = a_brew(db, HAKIM)
    assert hub.save_cup_taste(brew, SOME, source=PI) == SOME
    (cup,) = hub.recent_cups(HAKIM)
    assert (cup.brew_id, cup.taste, cup.score) == (brew, SOME, None)
    assert cup.taste.acidity is None
    hub.save_cup_taste(brew, CupTaste(acidity=1), source=PI)
    assert hub.recent_cups(HAKIM)[0].taste == CupTaste(acidity=1)
    hub.save_cup_taste(brew, CupTaste(), source=PI)
    assert hub.recent_cups(HAKIM)[0].taste == CupTaste()
    assert rows(db) == 0


def test_skipping_everything_keeps_nothing(hub: Hub, db: Engine) -> None:
    hub.save_cup_taste(a_brew(db, HAKIM), CupTaste(), source=PI)
    assert rows(db) == 0


def test_nobody_sees_or_scores_anothers_cups(hub: Hub, db: Engine) -> None:
    secret = hub.sign_in_phone(hub.make_phone_code(HAKIM, source=PI).code, source=IPHONE).secret
    his = a_brew(db, BROTHER)
    with pytest.raises(NotYourBrewError):
        hub.save_cup_taste_from_phone(secret, his, SOME, source=IPHONE)
    hub.save_cup_taste(his, SOME, source=PI)
    assert hub.recent_cups(HAKIM) == []
    own = a_brew(db, HAKIM)
    assert hub.save_cup_taste_from_phone(secret, own, SOME, source=IPHONE) == SOME


def test_the_shared_log_never_says_the_scores(hub: Hub, db: Engine) -> None:
    hub.save_cup_taste(a_brew(db, HAKIM), SOME, source=PI)
    entry = list_activity(db, limit=1)[0]
    assert (entry.action, entry.outcome) == (ActivityAction.CUP_TASTE_SAVED, DONE)
    assert entry.detail is None


@pytest.mark.parametrize("score", [0, 6, True])
def test_a_score_outside_1_to_5_is_refused(hub: Hub, db: Engine, score: int) -> None:
    with pytest.raises(RatingOutOfRangeError):
        hub.save_cup_taste(a_brew(db, HAKIM), CupTaste(body=score), source=PI)
    assert rows(db) == 0


def test_the_guest_and_a_running_brew_have_no_taste_to_score(hub: Hub, db: Engine) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        hub.save_cup_taste(a_brew(db, GUEST), SOME, source=PI)
    with pytest.raises(ProfileKeepsNothingError):
        hub.recent_cups(GUEST)
    running = a_brew(db, HAKIM, status=BrewStatus.STARTED)
    with pytest.raises(BrewNotRateableError):
        hub.save_cup_taste(running, SOME, source=PI)
    a_brew(db, HAKIM, started=False)
    assert hub.recent_cups(HAKIM) == []


def test_the_last_cups_come_newest_first_with_their_rating(hub: Hub, db: Engine) -> None:
    brews = [a_brew(db, HAKIM) for _ in range(RECENT_CUPS + 2)]
    hub.rate_brew(brews[-1], 5, source=PI)
    cups = hub.recent_cups(HAKIM)
    assert [cup.brew_id for cup in cups] == brews[::-1][:RECENT_CUPS]
    assert [cup.score for cup in cups[:2]] == [5, None]
