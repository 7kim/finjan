# 0042: A friend's recipe comes from its xBloom share link or a photo of its QR code, is shown first, and is added only on a tap

- Status: Accepted; reading the link again on save, keeping no link with the recipe, the photo's size and the QR library are working defaults for Hakim to confirm. To check with a real share link and a real QR code on both iPhones.
- Date: 27 Dec 2026
- Ticket: #45. Spec: FR-14, NFR-01, FR-49, NFR-16. Reuse (spec section 10): ha-xbloom's one recipe field that takes a name, id or share link.

## Decision

- **The share page, through xbloom-py.** xbloom-py 0.8.0 already reads one recipe by its share id from xBloom's public share page (`XBloomClient.get_recipe_by_share_id`), with no sign-in. The driver's new `XBloomSharedRecipes` calls it and turns the answer into an `AccountRecipe` with the same `account_recipe` the sync uses (decision 0010), so a shared recipe reaches core in the same shape as a synced one. It is the only new code that talks to xBloom.
- **One field takes a link, a share message or a bare id.** `share_id_from_text` (in `finjan.driver.shared`, no xbloom-py import) finds the first link in what was pasted, takes its `id` from the query or from after the `#`, and keeps a `+` as a `+` (xbloom-py's own reader would turn it into a space). Only `xbloom.com` and hosts under it count, so `share-h5.xbloom.com.example.net` is refused. A text with no link is read as a bare share id if it looks like one, as ha-xbloom's field does.
- **Preview first, nothing saved.** `POST /api/v1/profiles/{profile_id}/shared-recipes/preview` reads the recipe, runs the limits check without raising (`check_recipe`), and answers with its settings, `can_save`, `problems` (each setting outside the limits, by field, as an error's `fields` are) and `unreadable` (what Finjan couldn't read in xBloom's copy). It saves nothing and writes no log entry.
- **Adding reads the link again.** `POST /api/v1/profiles/{profile_id}/shared-recipes` takes the same link, reads it again, refuses it with `shared_recipe_unreadable` if anything couldn't be read, then runs `check_before_save` (NFR-01) and saves it as one of the profile's recipes made in Finjan (decision 0033). So what is saved is xBloom's copy at that moment, not something the phone sent back. It writes one log entry, `recipe_added_from_link`, with the recipe's id, name and share id, done or with the code it failed with (decision 0018). The guest keeps no recipes (`profile_keeps_nothing`, decision 0017).
- **Clear errors that add nothing.** `share_link_invalid` (422) for a text that isn't a share link, `shared_recipe_not_found` (404) for a link xBloom has no recipe for, `xbloom_unavailable` (502) when xBloom can't be reached or answers in a way Finjan can't read, `qr_code_unreadable` (422) for a picture with no readable code, and `shared_recipe_unreadable` (422). Each has its English and Arabic words.
- **QR codes: the iPhone sends grey levels, the hub reads them.** The iPhone app is plain HTTP on the tailnet (decision 0026), so Safari gives it no live camera and no clipboard API. **Scan a QR code** opens the camera through a file input (`capture="environment"`), draws the photo on a canvas scaled to at most 1600 px on its long side, and sends one grey level per pixel to `POST /api/v1/shared-recipes/read-qr?width=&height=` as `application/octet-stream`. The hub reads the code with zxing-cpp straight from those bytes, so it needs no image library, and returns the code's text, which the phone then previews like a pasted link. With two codes in one picture, the one holding an xBloom link wins. A picture over 2000 px on a side, or with more bytes than its size says, is refused before it is read.
- **A new dependency: zxing-cpp** (`>=3.2,<4`, Apache-2.0). It is the C++ port of the ZXing barcode reader, with abi3 wheels for Python 3.12+ on Linux aarch64 (the Pi) and x86_64 (CI), and no other dependencies. It is used only in `finjan.core.shared_recipes.qr`.
- **The iPhone view.** Home's "Recipes you made" panel has **Add from a QR code or link**. The view has **Scan a QR code**, a link field and **Show the recipe**. The preview shows the name and a few lines (dripper, dose and ratio, grind, pours and their water, bypass) and says whether it can be added. **Add to my recipes** adds it and goes back to home, where it shows under "Recipes you made". A recipe outside the limits shows the hub's line for each setting, and **Change it first** opens it in the editor as a new recipe (#42), where each failing field shows under itself. In Arabic every word is Arabic, with the hub's detail lines under them as every screen shows them (decision 0029).

## Working defaults (spec gaps)

- **Reading the link again on save.** Saving costs a second call to xBloom, and fails with `xbloom_unavailable` if xBloom went away between the preview and the tap. The other way, saving what the phone sends back, would let a changed recipe be logged as from the link.
- **No link kept with the recipe.** The saved recipe is an ordinary recipe made in Finjan. The share id is in its log entry only, so no migration is needed. Adding the same link twice makes two recipes. A column for where a recipe came from would be a small migration later.
- **The name.** A shared recipe keeps its name from xBloom, trimmed and cut to 200 characters; one with none is "Shared recipe". It can be renamed in the editor after it is added.
- **What a QR code may hold.** Finjan reads only xBloom share links (or a bare share id) from a code. xBloom's own QR codes are taken to hold the same link the app shares; a real code may show otherwise.
- **Photo size.** 1600 px on the long side is enough for a code that fills a good part of the photo, and keeps the upload under 2.6 MB.
- **No live scanning.** A live camera view needs HTTPS (`getUserMedia`), which the app doesn't have (decision 0026). A photo works over plain HTTP.

## Why

- Reusing xbloom-py's share reader and the sync's own conversion keeps every xBloom field name and code in the driver, and gives shared and synced recipes one shape.
- Adding through the recipes made in Finjan reuses the editor, the limits check on every save and ownership by profile, with no new table.
- Reading the QR code in the hub, from grey levels, keeps the phone to plain web APIs and the hub to one small library, rather than shipping a barcode reader to the phone.

## Tests

- `tests/test_shared_recipes.py`: share ids found in links, share messages, encoded links, links routed after `#` and bare ids; links that aren't xBloom's, look-alike hosts, links with no or broken ids, empty and too-long text refused in plain words; the share page read from canned, made-up answers through a fake HTTP session (a recipe, no such recipe, HTTP 404, 410 and 503, no connection, an odd answer, no answer at all); the preview checked against the limits, naming each field, with what couldn't be read, and always with a name; adding saves for that profile only, reads the link again and writes one log entry; a recipe outside the limits, one Finjan can't read and every bad link add nothing and are logged as failed; the limits check gets the request's source; the guest sees and adds nothing; made-up QR codes generated with zxing-cpp read back, also dim and with a second code beside them; pictures with no code or the wrong size are refused; and the same through the API.
- `tests/test_api_contract.py`: a case for each new operation and each status it documents.
- `tests/iphone_app/shared.test.mjs`: the paths, scaling a photo down, grey levels, the preview's lines and note in English and Arabic, every new error in English and Arabic, a hub that can't be reached, and **Change it first** opening the editor with the shared settings.
- All share links, share ids, recipes and QR codes are made up. No test reaches xBloom: the conftest refuses any real HTTP session.

## What follows

- **For Hakim, with a real share link:** share a recipe from the xBloom app, copy its link, and in Finjan on the iPhone tap **Add from a QR code or link**, paste it, tap **Show the recipe**, check the settings match the xBloom app, then **Add to my recipes**. It should show under "Recipes you made". If the link the app shares doesn't look like `https://share-h5.xbloom.com/?id=…`, send it to the reviewer: the parser may need its shape.
- **For Hakim, with a real QR code on both iPhones:** show a recipe's QR code in the xBloom app on one phone, and on the other tap **Scan a QR code** and photograph it. The recipe should show. Do the same in Arabic, and once in a dim room. If the code holds something other than a share link, the screen says it isn't one: send what it read to the reviewer.
- **On the Pi:** nothing new to check. The Pi has no camera flow in this ticket.
- Brewing a recipe made in Finjan, and so one added from a link, waits on #44 (decision 0033).
