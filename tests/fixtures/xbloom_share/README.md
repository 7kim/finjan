# Canned xBloom share answers

Made-up answers in the shape xbloom-py 0.8.0 reads from xBloom's public share page (`xbloom/client.py`, `get_recipe_by_share_id`), for the share link tests (#45). None of this came from a real share link: the share id, the recipe and its link are fake. The tests serve these files from a fake HTTP session, so no test reaches xBloom.

- `RecipeDetail.html.json`: one shared recipe
- `RecipeDetail.html.missing.json`: xBloom's answer for a share id it has no recipe for
