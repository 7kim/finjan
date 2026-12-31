"""The blind taste test (#102, FR-22): two recipes in a hidden order, then the reveal.

Until both cups are rated, each brew is saved under a stand-in: the id ``blind-7-a`` and the
name "Cup A", with no settings. History, ratings, the queue, the live status, the log, the
insights and the AI all read those, so none of them can say which recipe it is. The reveal
puts the real recipe on the saved brews. See ``docs/decisions/0074-blind-taste-test.md``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from finjan.core.recipes import Recipe
from finjan.core.storage import ActivityRow, BlindTestRow, BrewRow, CupRatingRow
from finjan.core.sync.local import recipe_from_json, recipe_to_json

RESULTS = 10
"""How many past tests are shown."""


@dataclass(frozen=True)
class BlindCup:
    stand_in: str
    brew_id: int | None = None
    """The newest finished brew of this cup, or None while it still has to be brewed."""
    score: int | None = None


@dataclass(frozen=True)
class BlindTest:
    """Where one person's open test stands. It never says which cup is which."""

    id: int
    recipes: tuple[str, ...]
    """The two recipes' names, by name: not in the order they are brewed."""
    cups: tuple[BlindCup, ...]
    water_ml: float
    """The most water either cup takes."""

    @property
    def to_brew(self) -> BlindCup | None:
        """The cup to brew next, or None once both are brewed."""
        return next((cup for cup in self.cups if cup.brew_id is None), None)


@dataclass(frozen=True)
class BlindResult:
    """A finished test: each cup's recipe and score, cup A first."""

    started_at: datetime
    recipes: tuple[str, ...]
    scores: tuple[int, ...]


def is_blind(recipe_id: str | None) -> bool:
    """True for a cup's stand-in id, which is all anyone sees until the reveal."""
    return recipe_id is not None and recipe_id.startswith("blind-")


def _stand_ins(row: BlindTestRow) -> tuple[str, str]:
    return f"blind-{row.id}-a", f"blind-{row.id}-b"


def _row(session: Session, stand_in: str) -> tuple[BlindTestRow, int]:
    _, test_id, letter = stand_in.split("-")
    return session.get_one(BlindTestRow, int(test_id)), "ab".index(letter)


def recipe_behind(engine: Engine, profile: str, stand_in: str) -> Recipe | None:
    """What to brew for a cup of this person's open test, named "Cup A" or "Cup B".

    None once the test is over, so a stopped test never brews its other cup.
    """
    with Session(engine) as session:
        row, at = _row(session, stand_in)
        if not row.open or row.profile != profile:
            return None
        return replace(recipe_from_json(row.recipes[at]), name=f"Cup {'AB'[at]}")


def most_water(session: Session, stand_in: str) -> Recipe:
    """The test's recipe that takes more water: what a hidden cup counts as until the reveal."""
    recipes = [recipe_from_json(saved) for saved in _row(session, stand_in)[0].recipes]
    return max(recipes, key=lambda recipe: recipe.water_ml)


def start(
    engine: Engine, profile: str, recipes: Sequence[tuple[str, Recipe]], now: datetime
) -> None:
    """Open a test of two recipes, given in the hidden order."""
    with Session(engine) as session:
        session.add(
            BlindTestRow(
                profile=profile,
                recipe_ids=[recipe_id for recipe_id, _ in recipes],
                recipes=[recipe_to_json(recipe) for _, recipe in recipes],
                started_at=now,
                open=True,
            )
        )
        session.commit()


def _open(session: Session, profile: str) -> BlindTestRow | None:
    return session.scalars(
        select(BlindTestRow).where(BlindTestRow.profile == profile, BlindTestRow.open)
    ).one_or_none()


def _cups(session: Session, row: BlindTestRow) -> tuple[BlindCup, ...]:
    cups = []
    for stand_in in _stand_ins(row):
        brewed = session.execute(
            select(BrewRow.id, CupRatingRow.score)
            .outerjoin(CupRatingRow, CupRatingRow.brew_id == BrewRow.id)
            .where(BrewRow.account_recipe_id == stand_in, BrewRow.status == "finished")
            .order_by(BrewRow.id.desc())
            .limit(1)
        ).first()
        cups.append(BlindCup(stand_in) if brewed is None else BlindCup(stand_in, *brewed))
    return tuple(cups)


def current(engine: Engine, profile: str) -> BlindTest | None:
    """The person's open test, or None."""
    with Session(engine) as session:
        row = _open(session, profile)
        if row is None:
            return None
        recipes = [recipe_from_json(saved) for saved in row.recipes]
        return BlindTest(
            id=row.id,
            recipes=tuple(sorted((one.name for one in recipes), key=str.casefold)),
            cups=_cups(session, row),
            water_ml=max(one.water_ml for one in recipes),
        )


def results(engine: Engine, profile: str) -> list[BlindResult]:
    """The person's finished tests, newest first."""
    query = (
        select(BlindTestRow)
        .where(BlindTestRow.profile == profile, BlindTestRow.scores.is_not(None))
        .order_by(BlindTestRow.id.desc())
        .limit(RESULTS)
    )
    with Session(engine) as session:
        return [
            BlindResult(
                # SQLite keeps no time zone; every time Finjan writes is UTC.
                started_at=row.started_at.replace(tzinfo=UTC),
                recipes=tuple(saved["name"] for saved in row.recipes),
                scores=tuple(row.scores or ()),
            )
            for row in session.scalars(query)
        ]


def reveal_when_rated(engine: Engine, profile: str) -> None:
    """End the test once both cups are rated, and keep the result."""
    with Session(engine) as session:
        row = _open(session, profile)
        if row is None:
            return
        scores = [cup.score for cup in _cups(session, row) if cup.score is not None]
        if len(scores) == len(row.recipes):
            row.scores = scores
            _reveal(session, row)
            session.commit()


def stop(engine: Engine, profile: str) -> None:
    """End the test with no result. The cups already brewed get their real names."""
    with Session(engine) as session:
        row = _open(session, profile)
        if row is not None:
            _reveal(session, row)
            session.commit()


def _reveal(session: Session, row: BlindTestRow) -> None:
    """Put the real recipes on everything saved under the stand-ins."""
    row.open = False
    for stand_in, recipe_id, recipe in zip(
        _stand_ins(row), row.recipe_ids, row.recipes, strict=True
    ):
        session.execute(
            update(BrewRow)
            .where(BrewRow.account_recipe_id == stand_in)
            .values(account_recipe_id=recipe_id, recipe_name=recipe["name"], recipe=recipe)
        )
        session.execute(
            update(CupRatingRow)
            .where(CupRatingRow.account_recipe_id == stand_in)
            .values(account_recipe_id=recipe_id)
        )
        session.execute(
            update(ActivityRow).where(ActivityRow.recipe_id == stand_in).values(recipe_id=recipe_id)
        )
