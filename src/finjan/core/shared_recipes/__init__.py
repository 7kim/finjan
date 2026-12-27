"""Recipes added from an xBloom share link or its QR code (#45, FR-14).

A person pastes a friend's share link, or photographs its QR code, and sees the
recipe before anything is saved. Saving reads the link again and adds the
recipe to that person's own recipes made in Finjan, after the limits check
(NFR-01). A link or code that can't be read adds nothing.

See ``docs/decisions/0042-recipes-from-share-links.md``.
"""

from finjan.core.shared_recipes.preview import (
    SHARED_NAME,
    SharedRecipePreview,
    read_shared_recipe,
)
from finjan.core.shared_recipes.qr import MAX_SIDE, read_qr_code

__all__ = [
    "MAX_SIDE",
    "SHARED_NAME",
    "SharedRecipePreview",
    "read_qr_code",
    "read_shared_recipe",
]
