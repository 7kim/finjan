# Canned xBloom account answers

Made-up answers in the shape xbloom-py 0.8.0 parses (`xbloom/client.py`, `_parse_recipe`), for the recipe sync tests (#14). None of this came from a real account, and the login, token and member id are fake. The tests serve these files from a fake HTTP session, so no test reaches xBloom.

- `tMemberLogin.thtml.json`: the sign-in answer
- `tuMyTeaRecipeCreated.tuhtml.json`: the account's own recipes
- `tuMyRecipeShared.tuhtml.json`: recipes saved from share links
