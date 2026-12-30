"""Cup ratings (FR-29, #55): a quick score after each brew, or a skip.

After a brew the person gives the cup a score from 1 to 5 in one tap, or skips.
A skip writes nothing and blocks nothing: the next brew never waits on a rating.
Each rating belongs to the brew's own profile, so it counts for the person who
brewed the cup, and the guest keeps none (Q-03). A profile's ratings feed its
recipe list's rating sort (#46, decision 0031), as the mean score of its own
rated cups of each recipe.

A person can also say how the cup tasted, in up to four scores (#178).

See ``docs/decisions/0034-cup-ratings.md``.
"""

from finjan.core.ratings.store import (
    HIGHEST_SCORE,
    LOWEST_SCORE,
    CupRating,
    cup_scores,
    get_rating,
    profile_ratings,
    rate_brew,
)
from finjan.core.ratings.taste import Cup, CupTaste, cup_tastes, recent_cups, save_cup_taste

__all__ = [
    "HIGHEST_SCORE",
    "LOWEST_SCORE",
    "Cup",
    "CupRating",
    "CupTaste",
    "cup_scores",
    "cup_tastes",
    "get_rating",
    "profile_ratings",
    "rate_brew",
    "recent_cups",
    "save_cup_taste",
]
