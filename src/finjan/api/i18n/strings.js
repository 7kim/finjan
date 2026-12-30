// Every word the Pi touchscreen and the iPhone app show, in English and Arabic (#31, NFR-16).
//
// One catalog for both surfaces, served by the hub at /i18n/strings.js. Each
// key has an English and an Arabic text; a test fails when a key is missing or
// empty in either language (tests/i18n/strings.test.mjs). Arabic pages run
// right to left; numbers keep Western digits (0 to 9) in both languages, so a
// weight or a time reads the same on every screen. See decision 0029.
//
// The hub's core writes its plain messages in English (decision 0013). In
// English the screens show them as the hub wrote them. In Arabic they show the
// Arabic text for the message's code ("hub.<code>"), and any detail line the
// hub wrote (a limit a recipe failed, the machine's own reason) as written.

/** The languages a profile can pick (`Language` in core). */
export const LANGUAGES = ["en", "ar"];

/** Used when a profile has no language, such as before a phone signs in. */
export const DEFAULT_LANGUAGE = "en";

const RTL = new Set(["ar"]);

export const STRINGS = {
  en: {
    // --- Both surfaces -----------------------------------------------------
    brand: "Finjan",
    "language.switch": "العربية",
    "language.switch_label": "Show Finjan in Arabic",
    "language.not_saved": "Finjan couldn't save the language, so it may change back next time.",
    "unit.grams": "{value} g",
    "unit.ml": "{value} ml",
    "unit.mg": "{value} mg",
    "unit.celsius": "{value} °C",
    "machine.checking": "Checking the machine…",
    "action.try_again": "Try again",
    "action.brew_anyway": "Brew anyway",

    // --- Pi touchscreen ----------------------------------------------------
    "pi.phones": "Phones",
    "pi.who": "Who's brewing?",
    "pi.who_note": "Tap your name, so the cup counts for you.",
    "pi.people_label": "People",
    "pi.no_people": "Finjan can't find anyone to brew for yet.",
    "pi.hello": "Hello, {name}",
    "pi.not_me": "Not you?",
    "pi.your_usual": "Your usual",
    "pi.no_usual": "No usual yet. Open one of your recipes and tap Make this my usual.",
    "pi.make_usual": "Make this my usual",
    "pi.usual_saved": "Saved as your usual.",
    "pi.pick": "Pick a recipe",
    "pi.sync": "Sync recipes",
    "pi.syncing": "Syncing…",
    "pi.sync_copying": "Copying your recipes from your xBloom account.",
    "pi.synced_new": "Synced. {count} new.",
    "pi.synced_same": "Synced. Your recipes are up to date.",
    "pi.recipes_label": "Synced recipes",
    "pi.no_recipes": "No recipes yet. Tap Sync recipes to copy them from your xBloom account.",
    "pi.cant_brew_tap": "Can't brew: tap to see why",
    "pi.cant_brew": "This recipe can't brew.",
    "pi.confirm_busy":
      "The machine is busy. Your brew will wait its turn, and ask this again then.",
    "pi.back": "Back",
    "pi.skip": "It's ready",
    "pi.brew": "Brew",
    "pi.turn_title": "Your turn: ready check",
    "pi.turn_note":
      "The brew before yours has finished. Put in fresh beans, a filter, water and a cup.",
    "pi.cancel": "Cancel this brew",
    "pi.done": "Done",
    "pi.back_to_recipes": "Back to recipes",
    "pi.queue_asking": "Asking for a place in the queue.",
    "pi.sending": "Sending the recipe to the machine.",
    "pi.cancelling": "Cancelling…",
    "pi.hub_unreachable_line": "Can't reach the Finjan hub.",
    "pi.idle_next": "Next brew",
    "pi.idle_nothing": "Nothing scheduled",
    "pi.idle_today": "Today at {time}",
    "pi.idle_tomorrow": "Tomorrow at {time}",
    "pi.idle_on_day": "{day} at {time}",
    "pi.idle_brew": "{recipe} for {name}",
    "pi.idle_beans": "Beans left",
    "pi.idle_beans_low": "{grams}, running low",
    // Guest mode (#38): a short menu Hakim picks, with nothing personal shown.
    "pi.guest": "Guest",
    "pi.guest_title": "Welcome",
    "pi.guest_pick": "Pick a coffee",
    "pi.guest_note": "Pick one, check the machine is ready, and brew. Nothing is kept for you.",
    "pi.guest_menu_label": "Guest menu",
    "pi.guest_empty": "There's nothing on the guest menu right now.",
    "pi.guest_settings": "Guest menu",
    "pi.guest_settings_note":
      "Tap a recipe to put it on the guest menu or take it off. Guests see only these, with no names, history or settings.",
    "pi.guest_settings_count": "{count} of {most} on the guest menu",
    "pi.guest_settings_label": "Your recipes for the guest menu",
    "pi.on_guest_menu": "On the guest menu",
    "pi.off_guest_menu": "Not on the guest menu",
    "pi.guest_no_recipes": "No brewable recipes yet. Sync your recipes first.",
    "ready.legend": "Ready to brew?",
    "ready.beans": "Beans in the grinder",
    "ready.filter": "A filter in the dripper",
    "ready.water": "Water in the tank",
    "ready.cup": "A cup under the dripper",
    "dripper.omni": "Omni dripper",
    "dripper.other": "Other dripper",
    "dripper.xpod": "xPod",
    "dripper.tea": "Tea",
    "dripper.unknown": "Unknown cup type",
    "busy.free": "The machine is free.",
    "busy.brewing": "The machine is busy with a brew.",
    "busy.waiting": {
      one: "The machine is busy. {count} more brew is waiting.",
      other: "The machine is busy. {count} more brews are waiting.",
    },
    // Who is brewing, and each waiting request's place (#33, FR-02).
    "queue.guest": "Guest",
    "busy.brewing_for": "The machine is brewing for {name}.",
    "busy.queue": "Waiting: {list}.",
    "busy.queue_place": "{position}. {name}",
    "busy.queue_separator": ", ",

    // What the screen shows for each brew and request.
    "view.starting": "Starting",
    "view.brewing": "Brewing",
    "view.brewing_message": "The machine has started. Your coffee is on its way.",
    "view.finished": "Finished",
    "view.finished_message": "Your coffee is ready.",
    "view.weight": "Weight: {value}",
    "view.time": "Time: {value}",
    "estimate.caffeine": "Estimated caffeine: {value}",
    "estimate.cost": "Estimated cost: {value}",
    "estimate.some_cups": "{line} (for {some} of {all} cups)",
    "estimate.no_cost": "Estimated cost: unknown, as no bag here has a price",
    "view.stopped": "Stopped",
    "view.stopped_message": "The brew was stopped before it finished.",
    "view.interrupted": "Interrupted",
    "view.interrupted_message": "Finjan restarted before this brew ended. Check the machine.",
    "view.failed": "The brew failed",
    "view.failed_message": "The brew failed.",
    "view.machine_reason": "The machine's reason: {reason}",
    "view.waiting": "Waiting its turn",
    "view.waiting_next": "The machine is busy. It's next, after the brew that is running now.",
    "view.waiting_place": "The machine is busy. It's number {position} in the queue.",
    "view.asking_message": "Put in fresh beans, a filter, water and a cup, then tick each one.",
    "view.cancelled": "Cancelled",
    "view.cancelled_message": "This brew was cancelled.",
    "view.not_started": "Didn't start",
    "view.not_started_message": "This brew didn't start.",
    "view.error": "Something went wrong",
    "view.error_status": "The hub answered with an error ({status}).",
    "view.unreachable": "Can't reach Finjan",
    "view.unreachable_pi":
      "The screen couldn't reach the hub. Make sure it is running, then try again.",

    // Short titles for an error code or a brew's failure.
    "title.not_on_standby": "Go back to the home screen",
    "title.machine_held": "Another device is connected",
    "title.low_water": "Water needed",
    "title.low_water_warning": "Not enough water?",
    "title.machine_busy": "The machine is busy",
    "title.machine_unavailable": "Can't reach the machine",
    "title.no_reply": "The machine didn't answer",
    "title.machine_refused": "The machine refused the brew",
    "title.machine_error": "The machine stopped the brew",
    "title.link_lost": "Lost the link to the machine",
    "title.recipe_not_found": "Recipe not found",
    "title.not_on_guest_menu": "Not on the guest menu",
    "title.recipe_not_brewable": "This recipe can't brew",
    "title.recipe_not_supported": "This recipe can't brew yet",
    "title.not_ready": "Not ready to brew",
    "title.ready_check_not_asked": "Not asking any more",
    "title.sync_failed": "The sync didn't work",

    // --- iPhone web app ----------------------------------------------------
    "app.opening": "Opening Finjan…",
    "app.signin_title": "Sign in this phone",
    "app.signin_note":
      "You do this once. On the Pi, open Phones and tap your name. Type the code it shows.",
    "app.code_label": "Code from the Pi",
    "app.signin_button": "Sign in",
    "app.code_short": "Type all 6 digits of the code from the Pi.",
    "app.this_phone": "This phone",
    "setup.title": "Setup",
    "setup.profile": "Profile",
    "setup.name": "Display name",
    "setup.save_name": "Save name",
    "setup.account": "xBloom account",
    "setup.email": "xBloom email",
    "setup.password": "xBloom password",
    "setup.save_account": "Save and sync",
    "setup.configured": "Login saved",
    "setup.not_configured": "No login saved",
    "setup.last_sync": "Last successful sync: {time}",
    "setup.no_sync": "No successful sync yet",
    "setup.sync_failed": "Sync failed: {reason}",
    "setup.saving": "Saving…",
    "setup.saved": "Saved.",
    "setup.save_failed": "Could not save this setting. Check the details and try again.",
    "setup.check_saved": "The hub did not reply. Reopen Setup to check whether it saved.",
    "card.brew": "Brew one cup",
    "card.save_recipe": "Save a new recipe",
    "card.change": "Change your recipe {name}",
    "card.add_beans": "Add a bag of beans",
    "card.confirm": "Confirm",
    "card.stop": "Stop",
    "card.undo": "Undo",
    "card.working": "One moment…",
    "card.grind": "Grind {grind}, {rpm} RPM",
    "card.no_grind": "No grinding",
    "card.water": "{ml} of water in all",
    "card.pour": "Pour {number}: {ml}, {temperature}, {pattern}, {flow} ml/s",
    "card.pause": "then wait {seconds} s",
    "card.shake_before": "shake before",
    "card.shake_after": "shake after",
    "card.bypass": "Bypass: {ml}, {temperature}",
    "card.ratio": "{grams} at 1:{ratio}",
    "card.origin": "From {origin}",
    "card.price": "Price {price}",
    "card.rest": "Best from day {from} to day {to} after roast",
    "card.stopped": "Stopped. Nothing happened.",
    "card.confirmed_brew": "Confirmed. To end the brew, use Stop the brew.",
    "card.confirmed": "Done.",
    "card.undone": "Undone.",
    "chat.open": "Ask Gahwaji",
    "chat.empty": "Ask about your recipes, your brews or your beans, in Arabic or English. Gahwaji can also brew, save a recipe or add beans: it shows you a card first, and nothing happens until you tap Confirm.",
    "chat.log": "Your chat with Gahwaji",
    "chat.you": "You",
    "chat.label": "Your question",
    "chat.send": "Send",
    "chat.thinking": "Gahwaji is thinking…",
    "chat.new": "New chat",
    "chat.back": "Back",
    "chat.privacy": "Your questions go to the AI chosen in Setup, Google Gemini or Claude, with your recipes, brews, ratings and beans, but not your name. On Gemini's free tier, Google can use them to improve its products. Finjan doesn't keep the chat.",
    "chat.key_refused": "The AI no longer accepts the hub's key. The owner can save a new one in Setup.",
    "chat.limit_reached": "The AI has no use left for now: its limit or credit is used up. Try again later.",
    "chat.no_reply": "The hub did not reply. Try again.",
    "ai.title": "AI for the whole hub",
    "ai.provider": "AI",
    "ai.key": "API key",
    "ai.save": "Test and save",
    "ai.remove": "Remove this key",
    "ai.loading": "Loading…",
    "ai.testing": "Testing the key…",
    "ai.works": "The key works and is saved.",
    "ai.removed": "The key is removed.",
    "ai.no_key": "No key saved",
    "ai.saved": "Key saved, not in use: Gemini answers while it has a key",
    "ai.in_use": "Key saved and in use",
    "ai.about_gemini": "Make a free key at aistudio.google.com. On Gemini's free tier, Google can use what is sent to improve its products. A key from a project with billing on avoids that.",
    "ai.about_claude": "Make a key at platform.claude.com. It is paid by use. A Claude subscription can't be used here.",
    "app.signout": "Sign out of this phone",
    "app.signout_confirm": "Sign out? You'll need a new code from the Pi to sign in again.",
    "app.signout_yes": "Sign out",
    "app.signout_no": "Keep me signed in",
    "app.hello": "Hello, {name}",
    "app.phone_note": "This is {name}'s phone, signed in on {day}.",
    "app.unreachable":
      "Check that Tailscale is on on this phone and that the Pi is plugged in, then try again.",
    "app.tailscale": "Turn on Tailscale",
    "app.answered": "Finjan answered {status}. Try again.",
    "app.machine_unread": "Finjan couldn't read the machine just now.",
    "app.machine_disconnected": "The machine isn't connected right now.",
    "app.machine_busy": "The machine is busy brewing.",
    "app.machine_ready": "The machine is ready.",
    // Brew my usual (#34).
    "app.usual": "Your usual",
    "app.usual_note": "Tap Brew, then tick the ready check.",
    "app.no_usual": "No usual yet",
    "app.no_usual_note": "Pick one of your recipes as your usual on the Pi, then brew it from here.",
    "app.asking_usual": "Asking Finjan for your usual.",
    "app.brew_unreachable":
      "Check that Tailscale is on, then try again. Finjan never brews the same tap twice.",

    // --- Sorting recipe lists (#46), on both surfaces ------------------------
    "sort.label": "Sort recipes",
    "sort.name": "Name",
    "sort.favourite": "Favourites",
    "sort.rating": "Rating",
    "sort.recent": "Recent",
    "sort.most_used": "Most used",
    "sort.note.favourite": "No favourites yet, so this list is in name order.",
    "sort.note.rating": "No cup ratings yet, so this list is in name order.",
    "sort.note.recent": "No brews yet, so this list is in name order.",
    "sort.note.most_used": "No brews yet, so this list is in name order.",
    "recipe.favourite": "Favourite",
    "recipe.not_brewed": "Not brewed yet",
    "recipe.brewed": { one: "Brewed once", other: "Brewed {count} times" },
    "recipe.rated": "Rated {rating}",
    "recipe.cant_brew": "Can't brew",
    "insights.title": "Your coffee",
    "insights.period_label": "Period",
    "insights.week": "Week",
    "insights.month": "Month",
    "insights.three_months": "3 months",
    "insights.total": "{cups}, {from} to {to}",
    "insights.cups": { one: "1 cup", other: "{count} cups" },
    "insights.by_recipe": "By recipe",
    "insights.by_bean": "By bean",
    "insights.no_bean": "No bag noted",
    "insights.water": "Water",
    "insights.any_water": "Any water",
    "insights.unread": "Finjan couldn't read your coffee just now.",
    "app.recipes_title": "Your recipes",
    "app.no_recipes": "No recipes yet. They show here once your xBloom recipes are synced.",
    "app.recipes_unread": "Finjan couldn't read your recipes just now.",

    // --- The live brew panel (#36, FR-04), on both surfaces ------------------
    "live.label": "Brewing now",
    "live.title": "Brewing now",
    "live.pour": "Pour {pour} of {pours}",
    "live.pour_only": "Pour {pour}",
    "live.before_pour": "Before the first pour",
    "live.weight": "Weight",
    "live.time_left": "Time left",
    "live.target": "Target temperature",
    "live.about": "About {value}",
    "live.not_reported": "Not reported yet",
    "live.room_temperature": "Room temperature",
    "live.boiling_point": "Boiling point",
    "live.stale_title": "The machine stopped reporting",
    "live.stale_message":
      "Finjan shows no numbers until it reports again, so nothing old reads as now. The brew may still be running, so check the machine.",
    "live.lost_title": "This screen lost the hub",
    "live.lost_message": "It shows no numbers until it can reach the Finjan hub again.",
    "live.stop": "Stop the brew",
    "live.stopping": "Stopping…",
    "live.stop_sent": "Stop sent. The machine is ending the brew.",
    "live.stop_unreachable":
      "The stop didn't reach the hub. Try again, or stop the brew at the machine.",
    "live.not_yours": "Only the person whose brew this is can stop it here. Anyone can stop it on the Pi's screen.",
    "live.tap_name_to_stop": "To stop your own brew, tap your name.",
    // The recipes a person makes in Finjan, and the editor (#42).
    "app.made_title": "Recipes you made",
    "app.no_made": "No recipes made in Finjan yet.",
    "app.made_unread": "Finjan couldn't read the recipes you made just now.",
    "adjust.open": "Change for one cup",
    "adjust.title": "Change {name} for one cup",
    "adjust.note": "Your saved recipe stays as it is. Every pour changes by the same share.",
    "adjust.dose": "Dose",
    "adjust.ratio": "Ratio",
    "adjust.less_dose": "Less coffee",
    "adjust.more_dose": "More coffee",
    "adjust.less_ratio": "Less water",
    "adjust.more_ratio": "More water",
    "adjust.pour": "Pour {number}: {ml}",
    "adjust.rounded": "Pour {number}: {ml} (rounded from {exact})",
    "adjust.bypass": "Bypass: {ml}",
    "adjust.total": "Total water: {ml}",
    "adjust.refused": "This is outside the machine's limits, so it can't be brewed or saved.",
    "adjust.unread": "Finjan couldn't work this out just now. Try again.",
    "adjust.bag": "Use the {grams} left in the bag",
    "adjust.brew": "Brew once",
    "adjust.save": "Save as new recipe",
    "adjust.saved": "Saved as {name}.",
    "adjust.not_saved": "It wasn't saved. Try again.",
    "adjust.line": "For this cup only: {grams} at 1:{ratio}",
    "decaf.suggest": "It's past your {time} caffeine cut-off. You might like decaf.",
    "decaf.suggest_bag": "It's past your {time} caffeine cut-off. You might like the decaf, {name}.",
    "decaf.title": "Caffeine cut-off",
    "decaf.note": "After this hour, Finjan suggests decaf before you brew. It never stops a brew.",
    "decaf.label": "Suggest decaf after",
    "decaf.off": "Never",
    "decaf.saved": "Saved.",
    "decaf.badge": "Decaf",
    "decaf.mark": "Mark as decaf",
    "decaf.unmark": "Not decaf",
    "tank.title": "Water tank",
    "tank.about": "about {ml}",
    "tank.left": "About {ml} of water left. This is an estimate.",
    "tank.unknown": "Not known until you say how much is in the tank.",
    "tank.uncertain": "A brew ended early, so this is less certain.",
    "tank.enough": {
      one: "Enough for 1 cup of {name}",
      other: "Enough for {count} cups of {name}",
    },
    "tank.short": "Not enough for {name}",
    "tank.full": "I filled it to the top",
    "tank.add": "I added {ml}",
    "tank.amount": "Amount of water (ml)",
    "tank.added": "I added this much",
    "tank.holds": "It holds this much now",
    "tank.bad_ml": "Type a number from 0 to {full}.",
    "tank.unread": "Finjan couldn't read the water estimate just now.",
    "pi.idle_tank": "Water left",
    "pi.idle_tank_unknown": "unknown",
    "care.title": "Machine care",
    "care.brush_grinder": "Brush the grinder",
    "care.cleaning_tablets": "Clean the grinder with tablets",
    "care.descale": "Descale the machine",
    "care.clean_tank": "Clean the water tank",
    "care.state_up_to_date": "Up to date",
    "care.state_due": "Due now",
    "care.state_overdue": "Overdue",
    "care.state_unknown": "Not known yet",
    "care.last_done": "Last done: {date}",
    "care.never_said": "Last done: unknown",
    "care.next_due": "Next due: {date}",
    "care.due_since": "Due since: {date}",
    "care.after_ground": "Next due: once the grinder has run",
    "care.counted_brews": "Brews counted: {counted} of {count}",
    "care.counted_grams": "Beans ground: {counted} of {count}",
    "care.snoozed": "Reminder is back on {date}",
    "care.done": "Done today",
    "care.snooze": "Remind me in 3 days",
    "care.edit": "Change the date or how often",
    "care.date": "Last done on",
    "care.every_brews": "Due every (brews)",
    "care.every_grams": "Due every (g of beans)",
    "care.every_days": "Due every (days)",
    "care.every_months": "Due every (months)",
    "care.whichever": "It's due at whichever comes first.",
    "care.bad_done_on": "Pick today or an earlier date.",
    "care.bad_count": "Type a whole number from 1 to 100000.",
    "care.bad_interval": "Type a whole number: up to 365 days, or 24 months.",
    "care.unread": "Finjan couldn't read the machine care just now.",
    "care.only_reminds": "These are only reminders. Finjan never starts a cleaning by itself.",
    "pi.idle_care": "Machine care due",
    "app.water_title": "Water",
    "water.in_use": "In use: {name}. Each brew is noted with it.",
    "water.none": "No water in use. Brews are saved without one.",
    "water.unread": "Finjan couldn't read the waters just now.",
    "water.use": "Use this water",
    "water.stop": "Don't note a water",
    "water.rename": "Rename",
    "water.remove": "Remove",
    "water.name": "Water name, such as a brand or Filter jug",
    "water.add": "Add a water",
    "water.save_name": "Save the name",
    "water.bad_name": "Type a name up to 100 characters that isn't on the list yet.",
    "app.beans_title": "Beans",
    "beans.in_use": "In use: {name}, {grams} left",
    "beans.low": "Running low: {grams} left in {name}",
    "beans.none": "No bags yet. Add the bag you're brewing from, and each brew takes its dose from it.",
    "beans.bag_line": "{left} of {weight} left",
    "beans.roasted": "Roasted {date}",
    "beans.in_use_badge": "In use",
    "beans.use": "Use this bag",
    "beans.add": "Add a bag",
    "beans.unread": "Finjan couldn't read the beans just now.",
    "beans.not_saved": "Finjan couldn't save that. Try again.",
    "beans.low_label": "Warn when a bag has less than (g)",
    "beans.low_save": "Save the level",
    "beans.low_saved": "Saved. Finjan warns below {grams}.",
    "beans.new_title": "Add a bag of beans",
    "beans.name": "Name",
    "beans.origin": "Origin (optional)",
    "beans.roast_date": "Roast date (optional)",
    "beans.weight": "Weight (g)",
    "beans.price": "Price (optional)",
    "beans.bad_name": "Type the beans' name.",
    "beans.bad_origin": "Make the origin shorter.",
    "beans.bad_weight_g": "Type a weight above 0 g, up to 5000 g.",
    "beans.bad_roast_date": "The roast date can't be in the future.",
    "beans.bad_price": "Type a price of 0 or more.",
    "beans.bad_grams": "Type a level from 0 to 5000 g.",
    "beans.status_resting": "Resting: ready from {from}",
    "beans.status_ready": "Ready: {from} to {to}",
    "beans.status_past": "Past its range: {from} to {to}",
    "beans.status_no_roast": "Rest unknown: no roast date",
    "beans.status_no_range": "Rest unknown: no resting range",
    "beans.offer": "Use next: {name}, the oldest that has finished resting.",
    "beans.offer_badge": "Use next",
    "beans.sort_label": "Sort bags",
    "beans.sort_roast": "Oldest roast first",
    "beans.sort_status": "By status",
    "beans.filter_label": "Show bags",
    "beans.filter_all": "All",
    "beans.filter_ready": "Ready",
    "beans.filter_past": "Past their range",
    "beans.filter_resting": "Resting",
    "beans.filter_unknown": "Unknown",
    "beans.filter_none": "No bags with that status.",
    "beans.rest_edit": "Resting days",
    "beans.rest_title": "Resting days: {name}",
    "beans.rest_note": "Counted from the roast date, such as 7 to 30. Leave both empty for no range. It's only advice: you can brew any bag.",
    "beans.rest_from": "Ready from day (optional)",
    "beans.rest_to": "Best until day (optional)",
    "beans.bad_rest_from_days": "Type whole days from 0 to 365, and fill in both.",
    "beans.bad_rest_to_days": "Type whole days up to 365, no earlier than the first day.",
    "pi.beans_in_use": "Beans: {name}",
    "pi.beans_change": "Change beans",
    "pi.beans_title": "Choose beans",
    "pi.beans_note": "Every brew takes its beans from the bag in use. The resting days are only advice.",
    "app.made_xbloom_written": "In your xBloom app",
    "app.made_xbloom_waiting": "Going to your xBloom app at the next sync",
    "app.made_xbloom_failed": "Not in your xBloom app yet. Finjan tries again at the next sync.",
    "app.made_xbloom_no_account": "Not in an xBloom app: this profile has no xBloom account linked.",
    "app.new_recipe": "New recipe",
    "editor.new_title": "New recipe",
    "editor.change_title": "Change recipe",
    "editor.limits_note": "Finjan checks every setting against the machine's limits when you save.",
    "editor.name": "Name",
    "editor.dripper": "Dripper",
    "editor.dose": "Dose (g)",
    "editor.ratio": "Ratio, water to coffee (1:N)",
    "editor.grind": "Grind (1 is finest, 0 skips the grinder)",
    "editor.grinder_speed": "Grinder speed (RPM)",
    "editor.pours": "Pours",
    "editor.pour": "Pour {number}",
    "editor.water": "Water (ml)",
    "editor.temperature": "Temperature",
    "editor.temp_degrees": "Degrees (°C)",
    "editor.temp_room": "Room temperature",
    "editor.temp_boiling": "Boiling point",
    "editor.pattern": "Pattern",
    "pattern.spiral": "Spiral",
    "pattern.ring": "Ring",
    "pattern.center": "Centre",
    "editor.flow": "Flow (ml/s)",
    "editor.pause": "Pause after it (s)",
    "editor.agitate_before": "Agitate before",
    "editor.agitate_after": "Agitate after",
    "editor.add_pour": "Add a pour",
    "editor.remove_pour": "Remove this pour",
    "editor.bypass": "Add bypass water",
    "editor.bypass_water": "Bypass water (ml)",
    "editor.bypass_temperature": "Bypass temperature",
    "editor.save": "Save",
    "editor.saving": "Saving…",
    "editor.cancel": "Cancel",
    "editor.required": "Fill this in.",
    "editor.not_number": "Type a number.",
    "editor.outside_limits": "Outside the machine's limits.",
    "editor.invalid": "Finjan can't use this value.",
    "editor.fix_fields": "Some settings need a change. Each one says what, next to it.",
    "editor.not_saved": "Finjan couldn't save the recipe. Your changes are still here.",
    "editor.not_found": "This recipe isn't one of yours any more, so Finjan couldn't save it.",
    // --- Rating a cup after it brews (#55), on both surfaces ------------------
    "rating.ask": "How was this cup?",
    "rating.scores_label": "Rate this cup from 1 to 5",
    "rating.score_label": "{score} out of 5",
    "rating.low": "Didn't like it",
    "rating.high": "Loved it",
    "rating.skip": "Skip",
    "rating.saving": "Saving your rating…",
    "rating.saved": "Thanks. You gave this cup {score} out of 5. Tap another score to change it.",
    "rating.not_saved": "Finjan couldn't save your rating. Tap a score to try again.",

    // A recipe's versions, and restoring one (#43).
    "editor.history": "History",
    "history.title": "History of {name}",
    "history.note": "Every save is kept. Restore one to make it the newest again.",
    "history.list": "Versions",
    "history.version": "Version {number}",
    "history.now": "In use now",
    "history.when": "{day}, {time}",
    "history.saved": "{when}, by {who} from {surface}",
    "history.saved_before": "{when}, by {who}",
    "history.restored_from": "Restored from version {number}",
    "history.summary": "{dose} at 1:{ratio}, grind {grind}",
    "history.pours": { one: "{count} pour", other: "{count} pours" },
    "history.restore": "Restore this version",
    "history.restoring": "Restoring…",
    "history.restored": "Version {from} is back, saved as version {to}.",
    "history.outside_limits": "This version is outside the machine's limits now, so Finjan can't restore it.",
    "history.not_found": "This version isn't there any more, so Finjan couldn't restore it.",
    "history.not_restored": "Finjan couldn't restore this version. Try again.",
    "history.unread": "Finjan couldn't read this recipe's history just now.",
    "history.back": "Back to the recipe",
    "surface.pi": "the Pi",
    "surface.iphone": "the iPhone",
    "surface.gahwaji": "Gahwaji",
    "surface.mcp": "an AI through MCP",
    "surface.widget": "the widget",
    "surface.alexa": "Alexa",
    "surface.schedule": "the schedule",

    // A friend's recipe, from an xBloom share link or its QR code (#45).
    "app.add_shared": "Add from a QR code or link",
    "shared.title": "Add a friend's recipe",
    "shared.note": "Scan the recipe's QR code, or paste its xBloom share link. You'll see the recipe before anything is added.",
    "shared.link": "xBloom share link",
    "shared.show": "Show the recipe",
    "shared.scan": "Scan a QR code",
    "shared.scan_note": "Take a photo with the code filling most of it.",
    "shared.reading": "Reading the recipe from xBloom…",
    "shared.reading_qr": "Reading the QR code…",
    "shared.empty": "Paste an xBloom share link first, or scan its QR code.",
    "shared.picture_unread": "Finjan couldn't open that picture. Try another photo.",
    "shared.unreachable": "Finjan couldn't reach the hub. Check that Tailscale is on, then try again. Nothing was added.",
    "shared.can_save": "Inside the machine's limits. Add it, and it shows in Recipes you made.",
    "shared.outside": "Some settings are outside the machine's limits, so it can't be added as it is. Change it first, or try another recipe.",
    "shared.unreadable": "Finjan can't read every setting of this recipe, so it can't be added.",
    "shared.line_dose": "{dose} at 1:{ratio}",
    "shared.line_grind": "Grind {grind} at {rpm} RPM",
    "shared.line_no_grind": "No grinding",
    "shared.line_pours": {
      one: "{count} pour, {water} in all",
      other: "{count} pours, {water} in all",
    },
    "shared.line_bypass": "Bypass water: {water}",
    "shared.save": "Add to my recipes",
    "shared.saving": "Adding…",
    "shared.change_first": "Change it first",
    "shared.cancel": "Cancel",

    // --- The hub's messages, by code ----------------------------------------
    // English shows the hub's own message; these are only for an answer with none.
    "hub.recipe_outside_limits": "This recipe is outside the machine's limits, so it can't brew.",
    "hub.recipe_not_brewable": "This recipe failed the machine limits check when it was synced.",
    "hub.recipe_not_found": "Finjan has no copy of this recipe. Sync your recipes, then try again.",
    "hub.recipe_version_not_found": "This recipe has no version with that number.",
    "hub.not_on_standby":
      "The machine isn't on its home screen. Go back to the home screen on the machine, then try again.",
    "hub.machine_held":
      "Another device, probably the xBloom app, is connected to the machine. Close it, then try again.",
    "hub.low_water": "The water tank is low. Fill the tank, then try again.",
    "hub.low_water_ml": "The water tank is low, and this brew needs {ml}. Fill the tank, then try again.",
    "hub.low_water_warning":
      "The water tank reads low and may not have enough for this brew. Fill the tank and brew again, or brew it anyway.",
    "hub.low_water_warning_ml":
      "The water tank reads low, with less left than this brew needs ({ml}). Fill the tank and brew again, or brew it anyway: the machine may run out part way.",
    "hub.sync_failed":
      "The recipe sync didn't finish. Your recipes on the hub are kept and still brew.",
    "hub.brew_request_not_found": "No brew request in the queue has that number.",
    "hub.not_your_brew_request": "Only the person who asked for this brew can cancel it.",
    "hub.brew_request_not_waiting": "This brew has started or left the queue, so it can't be cancelled.",
    "hub.machine_unavailable": "Finjan couldn't reach the machine. Check it is on and near the Pi.",
    "hub.machine_busy": "The machine is busy with something started at the machine.",
    "hub.machine_refused": "The machine refused the brew.",
    "hub.machine_no_reply":
      "The machine didn't answer, so Finjan can't tell whether it took the command. Check the machine.",
    "hub.recipe_not_supported": "Finjan can't send this recipe to the machine yet.",
    "hub.not_ready": "The ready check stopped the brew.",
    "hub.driver_error": "The machine reported another problem.",
    "hub.idempotency_key_reused": "This brew request was already used for another recipe.",
    "hub.brew_not_found": "Brew history has no brew with that number.",
    "hub.profile_not_found": "Finjan has no profile with that name.",
    "hub.profile_keeps_nothing": "The guest keeps no favourites, usual, language or history.",
    "hub.invalid_activity_source": "This request didn't say where it came from.",
    "hub.no_xbloom_account": "This profile has no xBloom account linked yet.",
    "hub.ready_check_needs_a_person": "Only a person can answer the ready check.",
    "hub.ready_check_not_asked": "This brew isn't waiting for its ready check.",
    "hub.phone_not_signed_in": "This phone isn't signed in.",
    "hub.sign_in_code_wrong":
      "That code isn't right, has run out or was already used. Ask the Pi for a new one.",
    "hub.phone_not_found": "No signed-in phone has that number.",
    "hub.pi_only": "Only the Pi itself can do this.",
    "hub.not_over_tailscale":
      "Finjan works on this phone over Tailscale only. Turn on Tailscale, then try again.",
    "hub.no_usual": "This profile hasn't picked a usual yet. Pick one, then brew it from here.",
    "hub.brew_not_running": "This brew isn't running now, so there is nothing to stop.",
    "hub.not_your_brew_to_stop":
      "Only the person whose brew this is can stop it from a phone. Anyone can stop it on the Pi's screen.",
    "hub.brew_not_stopped":
      "Finjan sent the stop, but the machine didn't take it. Stop the brew at the machine now.",
    "hub.bean_bag_not_found": "Finjan has no bag of beans with that number.",
    "hub.care_invalid": "That can't be saved. Check the date and the numbers.",
    "hub.water_not_found": "That water isn't on Finjan's list.",
    "hub.water_invalid": "Check the water's name: it is empty, too long or already on the list.",
    "hub.bean_bag_invalid": "Check the bag's details: one of them can't be right.",
    "hub.brew_not_rateable": "This cup can't be rated: its brew never started, or hasn't ended yet.",
    "hub.not_your_brew": "This cup is someone else's, so it can't be rated from this phone.",
    "hub.rating_out_of_range": "A cup's score is a whole number from 1 to 5.",
    "hub.share_link_invalid": "That isn't an xBloom share link. Share the recipe from the xBloom app, then try again.",
    "hub.shared_recipe_not_found": "xBloom has no recipe at this link. It may have been removed, or cut short.",
    "hub.xbloom_unavailable": "Finjan couldn't read the recipe from xBloom just now. Nothing was added. Try again in a moment.",
    "hub.qr_code_unreadable": "Finjan couldn't find a QR code in the picture. Fill the picture with the code, then try again.",
    "hub.shared_recipe_unreadable": "Finjan can't read every setting of this shared recipe, so it wasn't added.",
    "hub.not_on_guest_menu":
      "That recipe isn't on the guest menu. Pick one of the coffees on the guest screen.",
    "hub.guest_menu_full":
      "The guest menu already holds as many recipes as it can. Take one off before adding another.",
    "hub.owner_only": "Only the owner can do that.",
    "hub.owner_setup_invalid": "Finjan could not save this setup change.",
    "hub.confirm_needed": "A person has to confirm this first. Nothing happened.",
    "hub.card_closed": "This card can't be used any more. Ask Gahwaji again.",
    "hub.undo_too_late": "It's too late to undo this: it was used, changed or written to xBloom since.",
    "hub.ai_not_connected": "No AI is connected yet. The owner can save a key in Setup.",
    "hub.ai_key_refused": "The AI didn't accept this key. Check that it is copied whole and is for this AI.",
    "hub.ai_limit_reached": "This key has no use left for now: its limit or credit is used up.",
    "hub.ai_unavailable": "The AI didn't answer. Try again in a moment.",
    "hub.invalid_request": "The request doesn't match what the hub expects.",
    "hub.not_found": "There is nothing at that address.",
    "hub.method_not_allowed": "That address doesn't take this kind of request.",
    "hub.internal_error": "Something went wrong in the hub. The details are in the hub's log.",
    // A brew's failure, from history.
    "hub.failure.no_local_copy": "Finjan has no copy of this recipe on the Pi.",
    "hub.failure.not_brewable": "This recipe failed the machine limits check when it was synced.",
    "hub.failure.limits": "This recipe is outside the machine's limits now.",
    "hub.failure.not_ready": "The ready check stopped the brew.",
    "hub.failure.machine_unavailable": "Finjan couldn't reach the machine.",
    "hub.failure.machine_held": "Another device is connected to the machine.",
    "hub.failure.not_on_standby": "The machine wasn't on its home screen.",
    "hub.failure.low_water": "The water tank was low.",
    "hub.failure.low_water_warning": "The water tank read low, so Finjan warned before brewing.",
    "hub.failure.machine_busy": "The machine was busy.",
    "hub.failure.machine_refused": "The machine refused the brew.",
    "hub.failure.no_reply": "The machine didn't answer. Check the machine before you try again.",
    "hub.failure.recipe_not_supported": "Finjan can't send this recipe to the machine yet.",
    "hub.failure.machine_error": "The machine ended the brew with a fault. Finjan won't try again by itself.",
    "hub.failure.link_lost":
      "The link to the machine dropped during the brew, so Finjan can't tell how it ended.",
    "hub.failure.driver_error": "The machine reported another problem.",
    "hub.failure.stop_failed":
      "Water started before the grinder had run, and Finjan couldn't stop the brew. Stop it at the machine now.",
    "hub.stopped_whole_beans":
      "Water started before the grinder had run, so it was pouring onto whole beans. Finjan stopped the brew.",
    "hub.stopped_by_person": "The brew was stopped from Finjan, as asked.",
    "hub.firmware_warning":
      "The machine runs firmware {firmware}, but Finjan was tested on V12.0D.500. Brews may be refused or behave differently until it is updated.",
  },

  ar: {
    // --- Both surfaces -----------------------------------------------------
    brand: "فنجان",
    "language.switch": "English",
    "language.switch_label": "اعرض فنجان بالإنجليزية",
    "language.not_saved": "لم يتمكّن فنجان من حفظ اللغة، لذلك قد تعود كما كانت في المرة القادمة.",
    "unit.grams": "{value} غ",
    "unit.ml": "{value} مل",
    "unit.mg": "{value} ملغ",
    "unit.celsius": "{value} °م",
    "machine.checking": "جارٍ فحص الآلة…",
    "action.try_again": "حاول مرة أخرى",
    "action.brew_anyway": "حضّر على أي حال",

    // --- Pi touchscreen ----------------------------------------------------
    "pi.phones": "الهواتف",
    "pi.who": "من سيحضّر؟",
    "pi.who_note": "اضغط اسمك ليُحسب الكوب لك.",
    "pi.people_label": "الأشخاص",
    "pi.no_people": "لا يجد فنجان أحدًا للتحضير له بعد.",
    "pi.hello": "مرحبًا، {name}",
    "pi.not_me": "لست أنت؟",
    "pi.your_usual": "مشروبك المعتاد",
    "pi.no_usual": "لا يوجد مشروب معتاد بعد. افتح إحدى وصفاتك واضغط «اجعلها مشروبي المعتاد».",
    "pi.make_usual": "اجعلها مشروبي المعتاد",
    "pi.usual_saved": "حُفظت مشروبًا معتادًا لك.",
    "pi.pick": "اختر وصفة",
    "pi.sync": "مزامنة الوصفات",
    "pi.syncing": "جارٍ المزامنة…",
    "pi.sync_copying": "جارٍ نسخ وصفاتك من حسابك في xBloom.",
    "pi.synced_new": "تمت المزامنة. وصفات جديدة: {count}.",
    "pi.synced_same": "تمت المزامنة. وصفاتك محدّثة.",
    "pi.recipes_label": "الوصفات المتزامنة",
    "pi.no_recipes": "لا توجد وصفات بعد. اضغط «مزامنة الوصفات» لنسخها من حسابك في xBloom.",
    "pi.cant_brew_tap": "لا يمكن تحضيرها: اضغط لمعرفة السبب",
    "pi.cant_brew": "لا يمكن تحضير هذه الوصفة.",
    "pi.confirm_busy": "الآلة مشغولة. سينتظر تحضيرك دوره، وسيُطرح هذا السؤال مرة أخرى حينها.",
    "pi.back": "رجوع",
    "pi.skip": "الآلة جاهزة",
    "pi.brew": "حضّر",
    "pi.turn_title": "حان دورك: فحص الجاهزية",
    "pi.turn_note": "انتهى التحضير الذي قبلك. ضع حبوبًا جديدة وفلترًا وماءً وكوبًا.",
    "pi.cancel": "ألغِ هذا التحضير",
    "pi.done": "تم",
    "pi.back_to_recipes": "العودة إلى الوصفات",
    "pi.queue_asking": "جارٍ طلب مكان في قائمة الانتظار.",
    "pi.sending": "جارٍ إرسال الوصفة إلى الآلة.",
    "pi.cancelling": "جارٍ الإلغاء…",
    "pi.hub_unreachable_line": "تعذّر الوصول إلى مركز فنجان.",
    "pi.idle_next": "التحضير التالي",
    "pi.idle_nothing": "لا يوجد تحضير مجدول",
    "pi.idle_today": "اليوم الساعة {time}",
    "pi.idle_tomorrow": "غدًا الساعة {time}",
    "pi.idle_on_day": "{day} الساعة {time}",
    "pi.idle_brew": "{recipe} لـ {name}",
    "pi.idle_beans": "الحبوب المتبقية",
    "pi.idle_beans_low": "{grams}، أوشكت على النفاد",
    "pi.guest": "ضيف",
    "pi.guest_title": "أهلًا وسهلًا",
    "pi.guest_pick": "اختر قهوة",
    "pi.guest_note": "اختر واحدة، وتأكد أن الآلة جاهزة، ثم حضّرها. لا يُحفظ لك شيء.",
    "pi.guest_menu_label": "قائمة الضيوف",
    "pi.guest_empty": "لا يوجد شيء في قائمة الضيوف الآن.",
    "pi.guest_settings": "قائمة الضيوف",
    "pi.guest_settings_note":
      "اضغط وصفة لإضافتها إلى قائمة الضيوف أو إزالتها منها. لا يرى الضيوف إلا هذه الوصفات، بلا أسماء أو سجل أو إعدادات.",
    "pi.guest_settings_count": "{count} من {most} في قائمة الضيوف",
    "pi.guest_settings_label": "وصفاتك لقائمة الضيوف",
    "pi.on_guest_menu": "في قائمة الضيوف",
    "pi.off_guest_menu": "ليست في قائمة الضيوف",
    "pi.guest_no_recipes": "لا توجد وصفات قابلة للتحضير بعد. زامن وصفاتك أولًا.",
    "ready.legend": "جاهز للتحضير؟",
    "ready.beans": "حبوب في المطحنة",
    "ready.filter": "فلتر في المقطّر",
    "ready.water": "ماء في الخزان",
    "ready.cup": "كوب تحت المقطّر",
    "dripper.omni": "مقطّر Omni",
    "dripper.other": "مقطّر آخر",
    "dripper.xpod": "كبسولة xPod",
    "dripper.tea": "شاي",
    "dripper.unknown": "نوع كوب غير معروف",
    "busy.free": "الآلة متاحة.",
    "busy.brewing": "الآلة مشغولة بتحضير.",
    "busy.waiting": "الآلة مشغولة. في الانتظار: {count}.",
    "queue.guest": "ضيف",
    "busy.brewing_for": "الآلة تحضّر الآن لـ {name}.",
    "busy.queue": "في الانتظار: {list}.",
    "busy.queue_place": "الدور {position}: {name}",
    "busy.queue_separator": "، ",

    // What the screen shows for each brew and request.
    "view.starting": "جارٍ البدء",
    "view.brewing": "جارٍ التحضير",
    "view.brewing_message": "بدأت الآلة. قهوتك في الطريق.",
    "view.finished": "انتهى",
    "view.finished_message": "قهوتك جاهزة.",
    "view.weight": "الوزن: {value}",
    "view.time": "الوقت: {value}",
    "estimate.caffeine": "الكافيين التقديري: {value}",
    "estimate.cost": "التكلفة التقديرية: {value}",
    "estimate.some_cups": "{line} (لعدد {some} من {all} من الأكواب)",
    "estimate.no_cost": "التكلفة التقديرية: غير معروفة، فلا سعر لأي كيس هنا",
    "view.stopped": "توقّف",
    "view.stopped_message": "توقّف التحضير قبل أن ينتهي.",
    "view.interrupted": "انقطع",
    "view.interrupted_message": "أُعيد تشغيل فنجان قبل أن ينتهي هذا التحضير. تحقّق من الآلة.",
    "view.failed": "فشل التحضير",
    "view.failed_message": "فشل التحضير.",
    "view.machine_reason": "سبب الآلة: {reason}",
    "view.waiting": "ينتظر دوره",
    "view.waiting_next": "الآلة مشغولة. تحضيرك التالي، بعد التحضير الجاري الآن.",
    "view.waiting_place": "الآلة مشغولة. ترتيب تحضيرك {position} في قائمة الانتظار.",
    "view.asking_message": "ضع حبوبًا جديدة وفلترًا وماءً وكوبًا، ثم أشّر على كل واحد.",
    "view.cancelled": "أُلغي",
    "view.cancelled_message": "أُلغي هذا التحضير.",
    "view.not_started": "لم يبدأ",
    "view.not_started_message": "لم يبدأ هذا التحضير.",
    "view.error": "حدث خطأ",
    "view.error_status": "ردّ المركز بخطأ ({status}).",
    "view.unreachable": "تعذّر الوصول إلى فنجان",
    "view.unreachable_pi": "تعذّر على الشاشة الوصول إلى المركز. تأكّد من أنه يعمل، ثم حاول مرة أخرى.",

    // Short titles for an error code or a brew's failure.
    "title.not_on_standby": "ارجع إلى الشاشة الرئيسية",
    "title.machine_held": "جهاز آخر متصل",
    "title.low_water": "الماء مطلوب",
    "title.low_water_warning": "قد لا يكفي الماء",
    "title.machine_busy": "الآلة مشغولة",
    "title.machine_unavailable": "تعذّر الوصول إلى الآلة",
    "title.no_reply": "لم تردّ الآلة",
    "title.machine_refused": "رفضت الآلة التحضير",
    "title.machine_error": "أوقفت الآلة التحضير",
    "title.link_lost": "انقطع الاتصال بالآلة",
    "title.recipe_not_found": "لم يُعثر على الوصفة",
    "title.not_on_guest_menu": "ليست في قائمة الضيوف",
    "title.recipe_not_brewable": "لا يمكن تحضير هذه الوصفة",
    "title.recipe_not_supported": "لا يمكن تحضير هذه الوصفة بعد",
    "title.not_ready": "غير جاهز للتحضير",
    "title.ready_check_not_asked": "لم يعد السؤال قائمًا",
    "title.sync_failed": "لم تنجح المزامنة",

    // --- iPhone web app ----------------------------------------------------
    "app.opening": "جارٍ فتح فنجان…",
    "app.signin_title": "سجّل دخول هذا الهاتف",
    "app.signin_note":
      "تفعل هذا مرة واحدة فقط. على جهاز Pi، افتح «الهواتف» واضغط على اسمك، ثم اكتب الرمز الذي يظهر.",
    "app.code_label": "الرمز من جهاز Pi",
    "app.signin_button": "تسجيل الدخول",
    "app.code_short": "اكتب الأرقام الستة كلها من الرمز الظاهر على جهاز Pi.",
    "app.this_phone": "هذا الهاتف",
    "setup.title": "الإعداد",
    "setup.profile": "الملف الشخصي",
    "setup.name": "الاسم المعروض",
    "setup.save_name": "حفظ الاسم",
    "setup.account": "حساب xBloom",
    "setup.email": "البريد الإلكتروني في xBloom",
    "setup.password": "كلمة المرور في xBloom",
    "setup.save_account": "الحفظ والمزامنة",
    "setup.configured": "تم حفظ بيانات الدخول",
    "setup.not_configured": "لم تُحفظ بيانات الدخول",
    "setup.last_sync": "آخر مزامنة ناجحة: {time}",
    "setup.no_sync": "لا توجد مزامنة ناجحة بعد",
    "setup.sync_failed": "تعذّرت المزامنة: {reason}",
    "setup.saving": "جارٍ الحفظ…",
    "setup.saved": "تم الحفظ.",
    "setup.save_failed": "تعذّر حفظ هذا الإعداد. تحقّق من البيانات وحاول مجددًا.",
    "setup.check_saved": "لم يردّ المركز. افتح الإعداد مجددًا للتحقّق من الحفظ.",
    "card.brew": "تحضير كوب واحد",
    "card.save_recipe": "حفظ وصفة جديدة",
    "card.change": "تغيير وصفتك {name}",
    "card.add_beans": "إضافة كيس بن",
    "card.confirm": "تأكيد",
    "card.stop": "إيقاف",
    "card.undo": "تراجع",
    "card.working": "لحظة…",
    "card.grind": "الطحن {grind}، {rpm} دورة في الدقيقة",
    "card.no_grind": "بدون طحن",
    "card.water": "مجموع الماء {ml}",
    "card.pour": "الصبّة {number}: {ml}، {temperature}، {pattern}، {flow} مل/ث",
    "card.pause": "ثم انتظار {seconds} ث",
    "card.shake_before": "رجّ قبلها",
    "card.shake_after": "رجّ بعدها",
    "card.bypass": "ماء مباشر: {ml}، {temperature}",
    "card.ratio": "{grams} بنسبة 1:{ratio}",
    "card.origin": "من {origin}",
    "card.price": "السعر {price}",
    "card.rest": "الأفضل من اليوم {from} إلى اليوم {to} بعد التحميص",
    "card.stopped": "أُوقف. لم يحدث شيء.",
    "card.confirmed_brew": "تم التأكيد. لإنهاء التحضير، استخدم زر إيقاف التحضير.",
    "card.confirmed": "تم.",
    "card.undone": "تم التراجع.",
    "chat.open": "اسأل قهوجي",
    "chat.empty": "اسأل عن وصفاتك أو تحضيراتك أو حبوبك، بالعربية أو الإنجليزية. يمكن لقهوجي أيضًا التحضير أو حفظ وصفة أو إضافة حبوب: يعرض لك بطاقة أولًا، ولا يحدث شيء حتى تضغط تأكيد.",
    "chat.log": "محادثتك مع قهوجي",
    "chat.you": "أنت",
    "chat.label": "سؤالك",
    "chat.send": "إرسال",
    "chat.thinking": "قهوجي يفكّر…",
    "chat.new": "محادثة جديدة",
    "chat.back": "رجوع",
    "chat.privacy": "تُرسل أسئلتك إلى الذكاء الاصطناعي المختار في الإعداد، Google Gemini أو Claude، مع وصفاتك وتحضيراتك وتقييماتك وحبوبك، ولكن بدون اسمك. في الفئة المجانية من Gemini، يمكن أن تستخدمها Google لتحسين منتجاتها. لا يحتفظ Finjan بالمحادثة.",
    "chat.key_refused": "لم يعد الذكاء الاصطناعي يقبل مفتاح المركز. يمكن للمالك حفظ مفتاح جديد في الإعداد.",
    "chat.limit_reached": "لم يبقَ للذكاء الاصطناعي استخدام الآن: انتهى حدّه أو رصيده. حاول لاحقًا.",
    "chat.no_reply": "لم يردّ المركز. حاول مجددًا.",
    "ai.title": "الذكاء الاصطناعي للمركز كله",
    "ai.provider": "الذكاء الاصطناعي",
    "ai.key": "مفتاح API",
    "ai.save": "اختبار وحفظ",
    "ai.remove": "إزالة هذا المفتاح",
    "ai.loading": "جارٍ التحميل…",
    "ai.testing": "جارٍ اختبار المفتاح…",
    "ai.works": "المفتاح يعمل وتم حفظه.",
    "ai.removed": "تمت إزالة المفتاح.",
    "ai.no_key": "لا يوجد مفتاح محفوظ",
    "ai.saved": "المفتاح محفوظ وغير مستخدم: يجيب Gemini ما دام له مفتاح",
    "ai.in_use": "المفتاح محفوظ ومستخدم",
    "ai.about_gemini": "أنشئ مفتاحًا مجانيًا من aistudio.google.com. في الفئة المجانية من Gemini، يمكن أن تستخدم Google ما يُرسل لتحسين منتجاتها. يجنّبك ذلك مفتاح من مشروع مفعّل فيه الدفع.",
    "ai.about_claude": "أنشئ مفتاحًا من platform.claude.com. الدفع حسب الاستخدام. لا يمكن استخدام اشتراك Claude هنا.",
    "app.signout": "سجّل خروج هذا الهاتف",
    "app.signout_confirm": "تسجيل الخروج؟ ستحتاج إلى رمز جديد من جهاز Pi لتسجّل الدخول مرة أخرى.",
    "app.signout_yes": "تسجيل الخروج",
    "app.signout_no": "أبقني مسجّل الدخول",
    "app.hello": "أهلًا، {name}",
    "app.phone_note": "هذا هاتف {name}، سُجّل دخوله في {day}.",
    "app.unreachable": "تأكّد من تشغيل Tailscale على هذا الهاتف ومن توصيل جهاز Pi بالكهرباء، ثم حاول مرة أخرى.",
    "app.tailscale": "شغّل Tailscale",
    "app.answered": "ردّ فنجان بالرمز {status}. حاول مرة أخرى.",
    "app.machine_unread": "لم يتمكّن فنجان من قراءة حالة الآلة الآن.",
    "app.machine_disconnected": "الآلة غير متصلة الآن.",
    "app.machine_busy": "الآلة مشغولة بالتحضير.",
    "app.machine_ready": "الآلة جاهزة.",
    // Brew my usual (#34).
    "app.usual": "قهوتك المعتادة",
    "app.usual_note": "اضغط «حضّر»، ثم علّم على فحص الجاهزية.",
    "app.no_usual": "لا توجد قهوة معتادة بعد",
    "app.no_usual_note": "اختر إحدى وصفاتك لتكون قهوتك المعتادة على الـPi، ثم حضّرها من هنا.",
    "app.asking_usual": "جارٍ طلب قهوتك المعتادة من فنجان.",
    "app.brew_unreachable": "تأكد من تشغيل Tailscale، ثم حاول مرة أخرى. لا يحضّر فنجان الضغطة نفسها مرتين.",

    // --- ترتيب قوائم الوصفات (#46) ------------------------------------------
    "sort.label": "ترتيب الوصفات",
    "sort.name": "الاسم",
    "sort.favourite": "المفضّلة",
    "sort.rating": "التقييم",
    "sort.recent": "الأحدث",
    "sort.most_used": "الأكثر استخدامًا",
    "sort.note.favourite": "لا توجد وصفات مفضّلة بعد، لذلك القائمة مرتّبة حسب الاسم.",
    "sort.note.rating": "لا توجد تقييمات للأكواب بعد، لذلك القائمة مرتّبة حسب الاسم.",
    "sort.note.recent": "لا توجد تحضيرات بعد، لذلك القائمة مرتّبة حسب الاسم.",
    "sort.note.most_used": "لا توجد تحضيرات بعد، لذلك القائمة مرتّبة حسب الاسم.",
    "recipe.favourite": "مفضّلة",
    "recipe.not_brewed": "لم تُحضَّر بعد",
    "recipe.brewed": {
      one: "حُضّرت مرة واحدة",
      two: "حُضّرت مرتين",
      few: "حُضّرت {count} مرات",
      many: "حُضّرت {count} مرة",
      other: "حُضّرت {count} مرة",
    },
    "recipe.rated": "التقييم {rating}",
    "recipe.cant_brew": "لا يمكن تحضيرها",
    "insights.title": "قهوتك",
    "insights.period_label": "الفترة",
    "insights.week": "أسبوع",
    "insights.month": "شهر",
    "insights.three_months": "3 أشهر",
    "insights.total": "{cups}، من {from} إلى {to}",
    "insights.cups": {
      zero: "لا أكواب",
      one: "كوب واحد",
      two: "كوبان",
      few: "{count} أكواب",
      many: "{count} كوبًا",
      other: "{count} كوب",
    },
    "insights.by_recipe": "حسب الوصفة",
    "insights.by_bean": "حسب البن",
    "insights.no_bean": "لم يُسجَّل كيس",
    "insights.water": "الماء",
    "insights.any_water": "أي ماء",
    "insights.unread": "تعذّر على فنجان قراءة قهوتك الآن.",
    "app.recipes_title": "وصفاتك",
    "app.no_recipes": "لا توجد وصفات بعد. ستظهر هنا بعد مزامنة وصفاتك من xBloom.",
    "app.recipes_unread": "تعذّر على فنجان قراءة وصفاتك الآن.",

    // --- The live brew panel (#36, FR-04), on both surfaces ------------------
    "live.label": "يُحضَّر الآن",
    "live.title": "يُحضَّر الآن",
    "live.pour": "الصبّة {pour} من {pours}",
    "live.pour_only": "الصبّة {pour}",
    "live.before_pour": "قبل الصبّة الأولى",
    "live.weight": "الوزن",
    "live.time_left": "الوقت المتبقي",
    "live.target": "درجة الحرارة المستهدفة",
    "live.about": "حوالي {value}",
    "live.not_reported": "لم تُبلغ عنه الآلة بعد",
    "live.room_temperature": "حرارة الغرفة",
    "live.boiling_point": "درجة الغليان",
    "live.stale_title": "توقّفت الآلة عن الإبلاغ",
    "live.stale_message":
      "لا يعرض فنجان أي أرقام حتى تُبلغ الآلة من جديد، كي لا تبدو أرقام قديمة كأنها الآن. قد يكون التحضير مستمرًا، فتفقّد الآلة.",
    "live.lost_title": "فقدت هذه الشاشة الاتصال بالمركز",
    "live.lost_message": "لن تعرض أي أرقام حتى تصل إلى مركز فنجان من جديد.",
    "live.stop": "أوقف التحضير",
    "live.stopping": "جارٍ الإيقاف…",
    "live.stop_sent": "أُرسل أمر الإيقاف. الآلة تُنهي التحضير.",
    "live.stop_unreachable": "لم يصل أمر الإيقاف إلى المركز. حاول مرة أخرى، أو أوقف التحضير من الآلة.",
    "live.not_yours": "لا يوقفه هنا إلا صاحبه. يمكن لأي أحد إيقافه من شاشة الـ Pi.",
    "live.tap_name_to_stop": "لإيقاف تحضيرك، اضغط اسمك.",
    // الوصفات التي يصنعها الشخص في فنجان، ومحرّر الوصفات (#42).
    "app.made_title": "وصفات صنعتها",
    "app.no_made": "لم تصنع أي وصفة في فنجان بعد.",
    "app.made_unread": "تعذّر على فنجان قراءة الوصفات التي صنعتها الآن.",
    "adjust.open": "غيّر لكوب واحد",
    "adjust.title": "غيّر {name} لكوب واحد",
    "adjust.note": "تبقى وصفتك المحفوظة كما هي. تتغير كل الصبّات بالنسبة نفسها.",
    "adjust.dose": "الجرعة",
    "adjust.ratio": "النسبة",
    "adjust.less_dose": "بن أقل",
    "adjust.more_dose": "بن أكثر",
    "adjust.less_ratio": "ماء أقل",
    "adjust.more_ratio": "ماء أكثر",
    "adjust.pour": "الصبّة {number}: {ml}",
    "adjust.rounded": "الصبّة {number}: {ml} (مقرّبة من {exact})",
    "adjust.bypass": "الماء الجانبي: {ml}",
    "adjust.total": "مجموع الماء: {ml}",
    "adjust.refused": "هذا خارج حدود الآلة، فلا يمكن تحضيره أو حفظه.",
    "adjust.unread": "تعذّر على فنجان حساب ذلك الآن. حاول مجددًا.",
    "adjust.bag": "استخدم {grams} المتبقية في الكيس",
    "adjust.brew": "حضّر مرة واحدة",
    "adjust.save": "احفظها وصفة جديدة",
    "adjust.saved": "حُفظت باسم {name}.",
    "adjust.not_saved": "لم تُحفظ. حاول مجددًا.",
    "adjust.line": "لهذا الكوب فقط: {grams} بنسبة 1:{ratio}",
    "decaf.suggest": "تجاوزت الساعة {time}، حدّك للكافيين. قد يناسبك بن منزوع الكافيين.",
    "decaf.suggest_bag": "تجاوزت الساعة {time}، حدّك للكافيين. قد يناسبك البن منزوع الكافيين، {name}.",
    "decaf.title": "حد الكافيين",
    "decaf.note": "بعد هذه الساعة، يقترح فنجان بنًا منزوع الكافيين قبل التحضير. ولا يمنع أي تحضير.",
    "decaf.label": "اقترح منزوع الكافيين بعد",
    "decaf.off": "أبدًا",
    "decaf.saved": "تم الحفظ.",
    "decaf.badge": "منزوع الكافيين",
    "decaf.mark": "علّمه منزوع الكافيين",
    "decaf.unmark": "ليس منزوع الكافيين",
    "tank.title": "خزان الماء",
    "tank.about": "نحو {ml}",
    "tank.left": "بقي نحو {ml} من الماء. هذا تقدير.",
    "tank.unknown": "غير معروف حتى تذكر كم في الخزان.",
    "tank.uncertain": "انتهى تحضير قبل أوانه، فالتقدير أقل دقة.",
    "tank.enough": {
      zero: "لا يكفي لتحضير {name}",
      one: "يكفي لكوب واحد من {name}",
      two: "يكفي لكوبين من {name}",
      few: "يكفي لـ {count} أكواب من {name}",
      many: "يكفي لـ {count} كوبًا من {name}",
      other: "يكفي لـ {count} كوب من {name}",
    },
    "tank.short": "لا يكفي لتحضير {name}",
    "tank.full": "ملأته بالكامل",
    "tank.add": "أضفت {ml}",
    "tank.amount": "كمية الماء (مل)",
    "tank.added": "أضفت هذه الكمية",
    "tank.holds": "فيه هذه الكمية الآن",
    "tank.bad_ml": "اكتب رقمًا من 0 إلى {full}.",
    "tank.unread": "تعذّر على فنجان قراءة تقدير الماء الآن.",
    "pi.idle_tank": "الماء المتبقي",
    "pi.idle_tank_unknown": "غير معروف",
    "care.title": "العناية بالآلة",
    "care.brush_grinder": "نظّف المطحنة بالفرشاة",
    "care.cleaning_tablets": "نظّف المطحنة بالأقراص",
    "care.descale": "أزل ترسبات الكلس من الآلة",
    "care.clean_tank": "نظّف خزان الماء",
    "care.state_up_to_date": "لا يلزم شيء الآن",
    "care.state_due": "حان وقته",
    "care.state_overdue": "تأخّر موعده",
    "care.state_unknown": "غير معروف بعد",
    "care.last_done": "آخر مرة: {date}",
    "care.never_said": "آخر مرة: غير معروفة",
    "care.next_due": "الموعد القادم: {date}",
    "care.due_since": "مستحق منذ: {date}",
    "care.after_ground": "الموعد القادم: بعد أن تعمل المطحنة",
    "care.counted_brews": "التحضيرات المحسوبة: {counted} من {count}",
    "care.counted_grams": "البن المطحون: {counted} من {count}",
    "care.snoozed": "يعود التذكير في {date}",
    "care.done": "تم اليوم",
    "care.snooze": "ذكّرني بعد 3 أيام",
    "care.edit": "غيّر التاريخ أو التكرار",
    "care.date": "تاريخ آخر مرة",
    "care.every_brews": "كل (عدد التحضيرات)",
    "care.every_grams": "كل (غ من البن)",
    "care.every_days": "كل (أيام)",
    "care.every_months": "كل (أشهر)",
    "care.whichever": "يحين موعده عند أيهما أسبق.",
    "care.bad_done_on": "اختر اليوم أو تاريخًا سابقًا.",
    "care.bad_count": "اكتب عددًا صحيحًا من 1 إلى 100000.",
    "care.bad_interval": "اكتب عددًا صحيحًا: حتى 365 يومًا أو 24 شهرًا.",
    "care.unread": "تعذّر على فنجان قراءة العناية بالآلة الآن.",
    "care.only_reminds": "هذه تذكيرات فقط. لا يبدأ فنجان أي تنظيف بنفسه.",
    "pi.idle_care": "عناية مستحقة للآلة",
    "app.water_title": "الماء",
    "water.in_use": "المستخدم الآن: {name}. يُسجَّل مع كل تحضير.",
    "water.none": "لا يوجد ماء مستخدم. تُحفظ التحضيرات من دونه.",
    "water.unread": "تعذّر على فنجان قراءة قائمة الماء الآن.",
    "water.use": "استخدم هذا الماء",
    "water.stop": "لا تسجّل الماء",
    "water.rename": "غيّر الاسم",
    "water.remove": "أزل",
    "water.name": "اسم الماء، مثل علامة تجارية أو إبريق الفلتر",
    "water.add": "أضف ماء",
    "water.save_name": "احفظ الاسم",
    "water.bad_name": "اكتب اسمًا لا يزيد على 100 حرف وليس في القائمة.",
    "app.beans_title": "البن",
    "beans.in_use": "المستخدم الآن: {name}، المتبقي {grams}",
    "beans.low": "أوشك على النفاد: المتبقي {grams} في {name}",
    "beans.none": "لا توجد أكياس بعد. أضف الكيس الذي تحضّر منه، وسيأخذ كل تحضير جرعته منه.",
    "beans.bag_line": "المتبقي {left} من {weight}",
    "beans.roasted": "محمّص في {date}",
    "beans.in_use_badge": "قيد الاستخدام",
    "beans.use": "استخدم هذا الكيس",
    "beans.add": "أضف كيسًا",
    "beans.unread": "تعذّر على فنجان قراءة البن الآن.",
    "beans.not_saved": "تعذّر على فنجان الحفظ. حاول مرة أخرى.",
    "beans.low_label": "نبّهني عندما يقل الكيس عن (غ)",
    "beans.low_save": "احفظ الحد",
    "beans.low_saved": "تم الحفظ. سينبّهك فنجان عند أقل من {grams}.",
    "beans.new_title": "أضف كيس بن",
    "beans.name": "الاسم",
    "beans.origin": "المنشأ (اختياري)",
    "beans.roast_date": "تاريخ التحميص (اختياري)",
    "beans.weight": "الوزن (غ)",
    "beans.price": "السعر (اختياري)",
    "beans.bad_name": "اكتب اسم البن.",
    "beans.bad_origin": "اجعل المنشأ أقصر.",
    "beans.bad_weight_g": "اكتب وزنًا أكبر من 0 غ وحتى 5000 غ.",
    "beans.bad_roast_date": "لا يمكن أن يكون تاريخ التحميص في المستقبل.",
    "beans.bad_price": "اكتب سعرًا يساوي 0 أو أكثر.",
    "beans.bad_grams": "اكتب حدًا من 0 إلى 5000 غ.",
    "beans.status_resting": "في فترة الراحة: جاهز من {from}",
    "beans.status_ready": "جاهز: من {from} إلى {to}",
    "beans.status_past": "تجاوز فترته: من {from} إلى {to}",
    "beans.status_no_roast": "الراحة غير معروفة: لا يوجد تاريخ تحميص",
    "beans.status_no_range": "الراحة غير معروفة: لم تُحدَّد أيام الراحة",
    "beans.offer": "التالي: {name}، أقدم كيس انتهت فترة راحته.",
    "beans.offer_badge": "التالي",
    "beans.sort_label": "ترتيب الأكياس",
    "beans.sort_roast": "الأقدم تحميصًا أولًا",
    "beans.sort_status": "حسب الحالة",
    "beans.filter_label": "عرض الأكياس",
    "beans.filter_all": "الكل",
    "beans.filter_ready": "جاهز",
    "beans.filter_past": "تجاوز فترته",
    "beans.filter_resting": "في فترة الراحة",
    "beans.filter_unknown": "غير معروف",
    "beans.filter_none": "لا توجد أكياس بهذه الحالة.",
    "beans.rest_edit": "أيام الراحة",
    "beans.rest_title": "أيام الراحة: {name}",
    "beans.rest_note": "تُحسب من تاريخ التحميص، مثل 7 إلى 30. اترك الاثنين فارغين إن لم تكن هناك فترة. هذه نصيحة فقط: يمكنك التحضير من أي كيس.",
    "beans.rest_from": "جاهز من اليوم (اختياري)",
    "beans.rest_to": "الأفضل حتى اليوم (اختياري)",
    "beans.bad_rest_from_days": "اكتب أيامًا كاملة من 0 إلى 365، واملأ الاثنين.",
    "beans.bad_rest_to_days": "اكتب أيامًا كاملة حتى 365، ولا تسبق اليوم الأول.",
    "pi.beans_in_use": "البن: {name}",
    "pi.beans_change": "غيّر البن",
    "pi.beans_title": "اختر البن",
    "pi.beans_note": "يأخذ كل تحضير البن من الكيس المستخدم. أيام الراحة نصيحة فقط.",
    "app.made_xbloom_written": "في تطبيق xBloom لديك",
    "app.made_xbloom_waiting": "ستُرسَل إلى تطبيق xBloom لديك في المزامنة التالية",
    "app.made_xbloom_failed": "ليست في تطبيق xBloom لديك بعد. سيحاول فنجان مرة أخرى في المزامنة التالية.",
    "app.made_xbloom_no_account": "ليست في تطبيق xBloom: لا يوجد حساب xBloom مرتبط بهذا الملف الشخصي.",
    "app.new_recipe": "وصفة جديدة",
    "editor.new_title": "وصفة جديدة",
    "editor.change_title": "تعديل الوصفة",
    "editor.limits_note": "يتحقّق فنجان من كل إعداد مقابل حدود الآلة عند الحفظ.",
    "editor.name": "الاسم",
    "editor.dripper": "المقطّر",
    "editor.dose": "الجرعة (غ)",
    "editor.ratio": "النسبة: كم ضعفًا من الماء لوزن القهوة",
    "editor.grind": "الطحن (1 الأنعم، و0 بلا طحن)",
    "editor.grinder_speed": "سرعة المطحنة (دورة في الدقيقة)",
    "editor.pours": "الصبّات",
    "editor.pour": "الصبّة {number}",
    "editor.water": "الماء (مل)",
    "editor.temperature": "درجة الحرارة",
    "editor.temp_degrees": "بالدرجات المئوية",
    "editor.temp_room": "حرارة الغرفة",
    "editor.temp_boiling": "درجة الغليان",
    "editor.pattern": "طريقة الصبّ",
    "pattern.spiral": "حلزوني",
    "pattern.ring": "دائري",
    "pattern.center": "في المنتصف",
    "editor.flow": "التدفّق (مل في الثانية)",
    "editor.pause": "التوقّف بعدها (ثانية)",
    "editor.agitate_before": "رجّ قبلها",
    "editor.agitate_after": "رجّ بعدها",
    "editor.add_pour": "أضف صبّة",
    "editor.remove_pour": "احذف هذه الصبّة",
    "editor.bypass": "أضف ماءً مباشرًا إلى الكوب",
    "editor.bypass_water": "الماء المباشر (مل)",
    "editor.bypass_temperature": "حرارة الماء المباشر",
    "editor.save": "احفظ",
    "editor.saving": "جارٍ الحفظ…",
    "editor.cancel": "إلغاء",
    "editor.required": "املأ هذا الحقل.",
    "editor.not_number": "اكتب رقمًا.",
    "editor.outside_limits": "خارج حدود الآلة.",
    "editor.invalid": "لا يستطيع فنجان استخدام هذه القيمة.",
    "editor.fix_fields": "بعض الإعدادات تحتاج إلى تغيير، وبجانب كل واحد منها ما المطلوب.",
    "editor.not_saved": "تعذّر على فنجان حفظ الوصفة. تغييراتك ما زالت هنا.",
    "editor.not_found": "لم تعد هذه الوصفة من وصفاتك، لذلك تعذّر على فنجان حفظها.",
    // --- تقييم الكوب بعد تحضيره (#55) ------------------------------------------
    "rating.ask": "كيف كان هذا الكوب؟",
    "rating.scores_label": "قيّم هذا الكوب من 1 إلى 5",
    "rating.score_label": "{score} من 5",
    "rating.low": "لم يعجبني",
    "rating.high": "أعجبني كثيرًا",
    "rating.skip": "تخطّي",
    "rating.saving": "جارٍ حفظ تقييمك…",
    "rating.saved": "شكرًا. أعطيت هذا الكوب {score} من 5. اضغط تقييمًا آخر لتغييره.",
    "rating.not_saved": "تعذّر على فنجان حفظ تقييمك. اضغط تقييمًا للمحاولة مرة أخرى.",

    // نسخ الوصفة، واستعادة إحداها (#43).
    "editor.history": "السجلّ",
    "history.title": "سجلّ {name}",
    "history.note": "يحفظ فنجان كل حفظ. استعد نسخة لتصبح الأحدث من جديد.",
    "history.list": "النسخ",
    "history.version": "النسخة {number}",
    "history.now": "المستخدمة الآن",
    "history.when": "{day}، {time}",
    "history.saved": "{when}، حفظها {who} من {surface}",
    "history.saved_before": "{when}، حفظها {who}",
    "history.restored_from": "مستعادة من النسخة {number}",
    "history.summary": "{dose} بنسبة 1:{ratio}، الطحن {grind}",
    "history.pours": {
      zero: "بلا صبّات",
      one: "صبّة واحدة",
      two: "صبّتان",
      few: "{count} صبّات",
      many: "{count} صبّة",
      other: "{count} صبّة",
    },
    "history.restore": "استعد هذه النسخة",
    "history.restoring": "جارٍ الاستعادة…",
    "history.restored": "عادت النسخة {from}، وحُفظت بوصفها النسخة {to}.",
    "history.outside_limits": "هذه النسخة خارج حدود الآلة الآن، لذلك لا يستطيع فنجان استعادتها.",
    "history.not_found": "لم تعد هذه النسخة موجودة، لذلك تعذّر على فنجان استعادتها.",
    "history.not_restored": "تعذّر على فنجان استعادة هذه النسخة. حاول مرة أخرى.",
    "history.unread": "تعذّر على فنجان قراءة سجلّ هذه الوصفة الآن.",
    "history.back": "عُد إلى الوصفة",
    "surface.pi": "جهاز Pi",
    "surface.iphone": "الآيفون",
    "surface.gahwaji": "قهوجي",
    "surface.mcp": "ذكاء اصطناعي عبر MCP",
    "surface.widget": "الأداة المصغّرة",
    "surface.alexa": "أليكسا",
    "surface.schedule": "الجدول",

    // وصفة من صديق، من رابط مشاركة xBloom أو رمز QR الخاص به (#45).
    "app.add_shared": "أضف من رمز QR أو رابط",
    "shared.title": "أضف وصفة من صديق",
    "shared.note": "امسح رمز QR الخاص بالوصفة، أو الصق رابط مشاركتها من xBloom. سترى الوصفة قبل أن يُضاف أي شيء.",
    "shared.link": "رابط مشاركة xBloom",
    "shared.show": "اعرض الوصفة",
    "shared.scan": "امسح رمز QR",
    "shared.scan_note": "التقط صورة يملأ الرمز معظمها.",
    "shared.reading": "جارٍ قراءة الوصفة من xBloom…",
    "shared.reading_qr": "جارٍ قراءة رمز QR…",
    "shared.empty": "الصق رابط مشاركة من xBloom أولًا، أو امسح رمز QR الخاص به.",
    "shared.picture_unread": "تعذّر على فنجان فتح هذه الصورة. جرّب صورة أخرى.",
    "shared.unreachable": "تعذّر على فنجان الوصول إلى المركز. تأكّد من تشغيل Tailscale، ثم حاول مرة أخرى. لم يُضف شيء.",
    "shared.can_save": "ضمن حدود الآلة. أضفها، وستظهر في «وصفات صنعتها».",
    "shared.outside": "بعض الإعدادات خارج حدود الآلة، لذلك لا يمكن إضافتها كما هي. عدّلها أولًا، أو جرّب وصفة أخرى.",
    "shared.unreadable": "لا يستطيع فنجان قراءة كل إعدادات هذه الوصفة، لذلك لا يمكن إضافتها.",
    "shared.line_dose": "{dose} بنسبة 1:{ratio}",
    "shared.line_grind": "الطحن {grind} بسرعة {rpm} دورة في الدقيقة",
    "shared.line_no_grind": "بلا طحن",
    "shared.line_pours": "عدد الصبّات: {count}، ومجموع الماء {water}",
    "shared.line_bypass": "الماء المباشر: {water}",
    "shared.save": "أضفها إلى وصفاتي",
    "shared.saving": "جارٍ الإضافة…",
    "shared.change_first": "عدّلها أولًا",
    "shared.cancel": "إلغاء",

    // --- The hub's messages, by code ----------------------------------------
    "hub.recipe_outside_limits": "هذه الوصفة خارج حدود الآلة، لذلك لا يمكن تحضيرها.",
    "hub.recipe_not_brewable": "لم تجتز هذه الوصفة فحص حدود الآلة عند مزامنتها، لذلك لا يمكن تحضيرها.",
    "hub.recipe_not_found": "لا توجد لدى فنجان نسخة من هذه الوصفة. زامن وصفاتك، ثم حاول مرة أخرى.",
    "hub.recipe_version_not_found": "لا توجد لهذه الوصفة نسخة بهذا الرقم.",
    "hub.not_on_standby": "الآلة ليست على شاشتها الرئيسية. ارجع إلى الشاشة الرئيسية على الآلة، ثم حاول مرة أخرى.",
    "hub.machine_held":
      "جهاز آخر، على الأرجح تطبيق xBloom، متصل بالآلة. أغلق تطبيق xBloom أو أوقف البلوتوث في ذلك الهاتف، ثم حاول مرة أخرى.",
    "hub.low_water": "خزان الماء منخفض. املأ الخزان، ثم حاول مرة أخرى.",
    "hub.low_water_ml": "خزان الماء منخفض، وهذا التحضير يحتاج {ml}. املأ الخزان، ثم حاول مرة أخرى.",
    "hub.low_water_warning":
      "خزان الماء منخفض، وقد لا يكفي لهذا التحضير. املأ الخزان وحضّر مرة أخرى، أو حضّره على أي حال.",
    "hub.low_water_warning_ml":
      "خزان الماء منخفض، وما بقي فيه أقل مما يحتاجه هذا التحضير ({ml}). املأ الخزان وحضّر مرة أخرى، أو حضّره على أي حال: قد ينفد الماء في منتصف التحضير.",
    "hub.sync_failed": "لم تكتمل مزامنة الوصفات. وصفاتك على المركز محفوظة وما زال بالإمكان تحضيرها.",
    "hub.brew_request_not_found": "لا يوجد طلب تحضير بهذا الرقم في قائمة الانتظار.",
    "hub.not_your_brew_request": "لا يلغي هذا التحضير إلا من طلبه.",
    "hub.brew_request_not_waiting": "بدأ هذا التحضير أو خرج من قائمة الانتظار، لذلك لا يمكن إلغاؤه.",
    "hub.machine_unavailable": "تعذّر على فنجان الوصول إلى الآلة. تأكّد من أنها تعمل وقريبة من جهاز Pi.",
    "hub.machine_busy": "الآلة مشغولة بشيء بدأ عليها مباشرة.",
    "hub.machine_refused": "رفضت الآلة التحضير.",
    "hub.machine_no_reply": "لم تردّ الآلة، لذلك لا يعرف فنجان إن كانت قد استلمت الأمر. تحقّق من الآلة.",
    "hub.recipe_not_supported": "لا يستطيع فنجان إرسال هذه الوصفة إلى الآلة بعد.",
    "hub.not_ready": "أوقف فحص الجاهزية التحضير.",
    "hub.driver_error": "أبلغت الآلة عن مشكلة أخرى.",
    "hub.idempotency_key_reused": "سبق استخدام طلب التحضير هذا لوصفة أخرى.",
    "hub.brew_not_found": "لا يوجد في سجل التحضير تحضير بهذا الرقم.",
    "hub.profile_not_found": "لا يوجد لدى فنجان ملف شخصي بهذا الاسم.",
    "hub.profile_keeps_nothing": "لا يحتفظ الضيف بمفضلات أو تحضير معتاد أو لغة أو سجل.",
    "hub.invalid_activity_source": "لم يذكر هذا الطلب من أين جاء.",
    "hub.no_xbloom_account": "لم يُربط بهذا الملف الشخصي حساب xBloom بعد.",
    "hub.ready_check_needs_a_person": "لا يجيب على فحص الجاهزية إلا شخص.",
    "hub.ready_check_not_asked": "لا ينتظر هذا التحضير فحص الجاهزية.",
    "hub.phone_not_signed_in": "هذا الهاتف غير مسجّل الدخول.",
    "hub.sign_in_code_wrong": "هذا الرمز غير صحيح أو انتهت مدته أو استُخدم من قبل. اطلب رمزًا جديدًا من جهاز Pi.",
    "hub.phone_not_found": "لا يوجد هاتف مسجّل الدخول بهذا الرقم.",
    "hub.pi_only": "لا يفعل هذا إلا جهاز Pi نفسه.",
    "hub.not_over_tailscale": "يعمل فنجان على هذا الهاتف عبر Tailscale فقط. شغّل Tailscale، ثم حاول مرة أخرى.",
    "hub.no_usual": "لم يختر هذا الملف الشخصي قهوة معتادة بعد. اختر واحدة، ثم حضّرها من هنا.",
    "hub.brew_not_running": "هذا التحضير لا يعمل الآن، فلا شيء لإيقافه.",
    "hub.not_your_brew_to_stop": "لا يوقف هذا التحضير من الهاتف إلا صاحبه. يمكن لأي أحد إيقافه من شاشة الـ Pi.",
    "hub.brew_not_stopped": "أرسل فنجان أمر الإيقاف، لكن الآلة لم تستجب له. أوقف التحضير من الآلة الآن.",
    "hub.bean_bag_not_found": "لا يوجد في فنجان كيس بن بهذا الرقم.",
    "hub.care_invalid": "لا يمكن حفظ ذلك. تحقق من التاريخ والأعداد.",
    "hub.water_not_found": "هذا الماء ليس في قائمة فنجان.",
    "hub.water_invalid": "تحقق من اسم الماء: إنه فارغ أو طويل جدًا أو موجود في القائمة.",
    "hub.bean_bag_invalid": "تحقق من تفاصيل الكيس: أحدها غير صحيح.",
    "hub.brew_not_rateable": "لا يمكن تقييم هذا الكوب: لم يبدأ تحضيره أو لم ينتهِ بعد.",
    "hub.not_your_brew": "هذا الكوب لشخص آخر، لذلك لا يمكن تقييمه من هذا الهاتف.",
    "hub.rating_out_of_range": "تقييم الكوب عدد صحيح من 1 إلى 5.",
    "hub.share_link_invalid": "هذا ليس رابط مشاركة من xBloom. شارك الوصفة من تطبيق xBloom، ثم حاول مرة أخرى.",
    "hub.shared_recipe_not_found": "لا توجد وصفة على هذا الرابط في xBloom. ربما حُذفت، أو أن الرابط ناقص.",
    "hub.xbloom_unavailable": "تعذّر على فنجان قراءة الوصفة من xBloom الآن. لم يُضف شيء. حاول مرة أخرى بعد قليل.",
    "hub.qr_code_unreadable": "لم يجد فنجان رمز QR في الصورة. اجعل الرمز يملأ الصورة، ثم حاول مرة أخرى.",
    "hub.shared_recipe_unreadable": "لا يستطيع فنجان قراءة كل إعدادات هذه الوصفة المشاركة، لذلك لم تُضف.",
    "hub.not_on_guest_menu": "هذه الوصفة ليست في قائمة الضيوف. اختر إحدى القهوات في شاشة الضيوف.",
    "hub.guest_menu_full": "قائمة الضيوف ممتلئة. أزل وصفة قبل إضافة أخرى.",
    "hub.owner_only": "هذا الإجراء متاح للمالك فقط.",
    "hub.owner_setup_invalid": "تعذّر على فنجان حفظ هذا التغيير في الإعداد.",
    "hub.confirm_needed": "يجب أن يؤكد شخص هذا أولًا. لم يحدث شيء.",
    "hub.card_closed": "لم يعد بالإمكان استخدام هذه البطاقة. اسأل قهوجي مجددًا.",
    "hub.undo_too_late": "فات أوان التراجع: استُخدم هذا أو تغيّر أو كُتب إلى xBloom منذ ذلك الحين.",
    "hub.ai_not_connected": "لا يوجد ذكاء اصطناعي متصل بعد. يمكن للمالك حفظ مفتاح في الإعداد.",
    "hub.ai_key_refused": "لم يقبل الذكاء الاصطناعي هذا المفتاح. تأكّد من نسخه كاملًا ومن أنه لهذا المزوّد.",
    "hub.ai_limit_reached": "لم يبقَ لهذا المفتاح استخدام الآن: انتهى حدّه أو رصيده.",
    "hub.ai_unavailable": "لم يُجب الذكاء الاصطناعي. حاول مجددًا بعد قليل.",
    "hub.invalid_request": "لا يطابق الطلب ما يتوقعه المركز.",
    "hub.not_found": "لا يوجد شيء على هذا العنوان.",
    "hub.method_not_allowed": "لا يقبل هذا العنوان هذا النوع من الطلبات.",
    "hub.internal_error": "حدث خطأ في المركز. التفاصيل في سجلّه.",
    // A brew's failure, from history.
    "hub.failure.no_local_copy": "لا توجد لدى فنجان نسخة من هذه الوصفة على جهاز Pi.",
    "hub.failure.not_brewable": "لم تجتز هذه الوصفة فحص حدود الآلة عند مزامنتها.",
    "hub.failure.limits": "هذه الوصفة خارج حدود الآلة الآن.",
    "hub.failure.not_ready": "أوقف فحص الجاهزية التحضير.",
    "hub.failure.machine_unavailable": "تعذّر على فنجان الوصول إلى الآلة.",
    "hub.failure.machine_held": "جهاز آخر متصل بالآلة.",
    "hub.failure.not_on_standby": "لم تكن الآلة على شاشتها الرئيسية.",
    "hub.failure.low_water": "كان خزان الماء منخفضًا.",
    "hub.failure.low_water_warning": "كان خزان الماء منخفضًا، فنبّه فنجان قبل التحضير.",
    "hub.failure.machine_busy": "كانت الآلة مشغولة.",
    "hub.failure.machine_refused": "رفضت الآلة التحضير.",
    "hub.failure.no_reply": "لم تردّ الآلة. تحقّق من الآلة قبل أن تحاول مرة أخرى.",
    "hub.failure.recipe_not_supported": "لا يستطيع فنجان إرسال هذه الوصفة إلى الآلة بعد.",
    "hub.failure.machine_error": "أنهت الآلة التحضير بعطل. لن يحاول فنجان مرة أخرى من تلقاء نفسه.",
    "hub.failure.link_lost": "انقطع الاتصال بالآلة أثناء التحضير، لذلك لا يعرف فنجان كيف انتهى.",
    "hub.failure.driver_error": "أبلغت الآلة عن مشكلة أخرى.",
    "hub.failure.stop_failed": "بدأ الماء قبل أن تعمل المطحنة، ولم يتمكّن فنجان من إيقاف التحضير. أوقفه من الآلة الآن.",
    "hub.stopped_whole_beans": "بدأ الماء قبل أن تعمل المطحنة، فكان يُصبّ على حبوب كاملة. أوقف فنجان التحضير.",
    "hub.stopped_by_person": "أُوقف التحضير من فنجان، كما طُلب.",
    "hub.firmware_warning":
      "تعمل الآلة بالبرنامج الثابت {firmware}، لكن فنجان اختُبر على V12.0D.500. قد تُرفض التحضيرات أو تعمل بشكل مختلف حتى تُحدَّث الآلة.",
  },
};

/** The language to use for `language`: itself when Finjan has it, or else English. */
export function pickLanguage(language) {
  return LANGUAGES.includes(language) ? language : DEFAULT_LANGUAGE;
}

/** `rtl` for Arabic, `ltr` for English. */
export function direction(language) {
  return RTL.has(pickLanguage(language)) ? "rtl" : "ltr";
}

/** The other language, for the switch button. */
export function otherLanguage(language) {
  return pickLanguage(language) === "ar" ? "en" : "ar";
}

/** True when Finjan has a text for `key`, in English and Arabic. */
export function has(key) {
  return LANGUAGES.every((language) => key in STRINGS[language]);
}

function plural(language, forms, count) {
  const rule = new Intl.PluralRules(language).select(count);
  return forms[rule] ?? forms.other;
}

/**
 * The text for `key` in `language`, with `{name}` filled from `params`.
 * A text with plural forms picks one by `params.count`. An unknown key throws,
 * so a missing text shows up in the tests, not on a screen.
 */
export function t(language, key, params = {}) {
  const lang = pickLanguage(language);
  let text = STRINGS[lang][key];
  if (text === undefined) throw new Error(`No ${lang} text for ${key}`);
  if (typeof text === "object") text = plural(lang, text, Number(params.count ?? 0));
  return text.replace(/\{(\w+)\}/g, (whole, name) =>
    name in params ? String(params[name]) : whole,
  );
}

/**
 * A message the hub wrote. English shows the hub's own words when it gave any;
 * Arabic shows Finjan's Arabic text for its code (`key`).
 */
export function hubText(language, key, english, params = {}) {
  if (pickLanguage(language) === "en" && typeof english === "string" && english) return english;
  return t(language, has(key) ? key : "view.error", params);
}

/**
 * How the queue names who a brew request is for (#33): the guest as Guest in
 * the screen's language, anyone else by their profile's name. Null with no one.
 */
export function queueName(person, language = DEFAULT_LANGUAGE) {
  if (!person) return null;
  return person.guest ? t(language, "queue.guest") : person.name;
}

/**
 * Whose brew is running and who waits, each with their place, from the hub's
 * queue (#33, FR-02), such as "The machine is brewing for Hakim. Waiting: 1.
 * Guest." Null when the queue names no running brew, such as a brew started at
 * the machine itself.
 */
export function queueLine(queue, language = DEFAULT_LANGUAGE) {
  const name = queueName(queue?.running?.who, language);
  if (!name) return null;
  const brewing = t(language, "busy.brewing_for", { name });
  const waiting = Array.isArray(queue.waiting) ? queue.waiting.filter((request) => request.who) : [];
  if (waiting.length === 0) return brewing;
  const list = waiting
    .map((request) =>
      t(language, "busy.queue_place", {
        position: request.position,
        name: queueName(request.who, language),
      }),
    )
    .join(t(language, "busy.queue_separator"));
  return `${brewing} ${t(language, "busy.queue", { list })}`;
}

/** A number with at most one decimal, in Western digits in both languages. */
export function formatNumber(value) {
  return String(Math.round(value * 10) / 10);
}

/** Grams with at most one decimal, such as 241.5 g or 241.5 غ. */
export function formatGrams(grams, language = DEFAULT_LANGUAGE) {
  return t(language, "unit.grams", { value: formatNumber(grams) });
}

/** Millilitres, such as 250 ml or 250 مل. */
export function formatMl(ml, language = DEFAULT_LANGUAGE) {
  return t(language, "unit.ml", { value: formatNumber(ml) });
}

/** Seconds as m:ss, such as 3:05, the same in both languages. */
export function formatSeconds(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(whole / 60);
  const rest = String(whole % 60).padStart(2, "0");
  return `${minutes}:${rest}`;
}

/** A day such as 27 Dec 2026, or 27 ديسمبر 2026: Western digits in both languages. */
export function formatDay(when, language = DEFAULT_LANGUAGE) {
  const locale = pickLanguage(language) === "ar" ? "ar-AE-u-nu-latn" : "en-GB";
  return new Date(when).toLocaleDateString(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** A date from the hub, such as 2026-12-20, as a day in words. Noon keeps it that day anywhere near. */
export const plainDay = (date, language) => formatDay(`${date}T12:00:00Z`, language);

/**
 * A cup's or a period's caffeine and cost in words, each called an estimate (#57).
 * A total that leaves some cups out says how many it covers.
 */
export function estimateLines(found, language = DEFAULT_LANGUAGE) {
  const line = (key, value, covered) => {
    const text = t(language, key, { value });
    if (found.cups === undefined || covered === found.cups) return text;
    return t(language, "estimate.some_cups", { line: text, some: covered, all: found.cups });
  };
  const lines = [];
  if (typeof found.estimated_caffeine_mg === "number") {
    const mg = t(language, "unit.mg", { value: found.estimated_caffeine_mg });
    lines.push(line("estimate.caffeine", mg, found.caffeine_cups));
  }
  if (typeof found.estimated_cost === "number") {
    lines.push(line("estimate.cost", found.estimated_cost.toFixed(2), found.cost_cups));
  }
  return lines;
}

/** A cup's dose and ratio when they were changed for it alone (#171), or no line. */
export function oneTimeLines(brew, language = DEFAULT_LANGUAGE) {
  if (!brew.one_time || !brew.settings) return [];
  return [changeLine(brew.settings, language)];
}

/** Another dose and ratio in words: a brew's settings, or the change itself. */
export function changeLine({ dose_g: dose, ratio }, language = DEFAULT_LANGUAGE) {
  const grams = formatGrams(dose, language);
  return t(language, "adjust.line", { grams, ratio: formatNumber(ratio) });
}

/** How many whole cups of a recipe the tank's estimate allows (#166), or null when unknown. */
export function cupsLeft(tank, recipe) {
  if (typeof tank?.left_ml !== "number" || !(recipe?.water_ml > 0)) return null;
  return Math.floor(tank.left_ml / recipe.water_ml);
}

/** The tank in words: what is left, how sure that is, and the cups of a recipe it allows. */
export function tankLines(tank, recipe, language = DEFAULT_LANGUAGE) {
  if (typeof tank?.left_ml !== "number") return [t(language, "tank.unknown")];
  const lines = [t(language, "tank.left", { ml: formatMl(tank.left_ml, language) })];
  const cups = cupsLeft(tank, recipe);
  if (cups !== null) {
    const key = cups === 0 ? "tank.short" : "tank.enough";
    lines.push(t(language, key, { count: cups, name: recipe.name }));
  }
  if (tank.uncertain) lines.push(t(language, "tank.uncertain"));
  return lines;
}

/** A care task's lines under its name (#58): its state first, then its dates and count. */
export function careLines(task, language = DEFAULT_LANGUAGE) {
  const due = task.state === "due" || task.state === "overdue";
  const day = (key, date) => t(language, key, { date: plainDay(date, language) });
  const lines = [
    t(language, `care.state_${task.state}`),
    task.done_on ? day("care.last_done", task.done_on) : t(language, "care.never_said"),
  ];
  if (task.next_due) lines.push(day(due ? "care.due_since" : "care.next_due", task.next_due));
  else if (task.task === "brush_grinder" && task.done_on) lines.push(t(language, "care.after_ground"));
  if (task.count_unit) {
    const amount = (n) => (task.count_unit === "grams" ? formatGrams(n, language) : formatNumber(n));
    const values = { counted: amount(task.counted), count: amount(task.count) };
    lines.push(t(language, `care.counted_${task.count_unit}`, values));
  }
  if (due && task.snoozed_until) lines.push(day("care.snoozed", task.snoozed_until));
  return lines;
}

/** What a bag has left of its weight, and its roast date when known (#51). */
export function bagLine(bag, language = DEFAULT_LANGUAGE) {
  const grams = t(language, "beans.bag_line", {
    left: formatGrams(bag.grams_left, language),
    weight: formatGrams(bag.weight_g, language),
  });
  const left = bag.decaf ? `${t(language, "decaf.badge")} · ${grams}` : grams;
  if (!bag.roast_date) return left;
  return `${left} · ${t(language, "beans.roasted", { date: plainDay(bag.roast_date, language) })}`;
}

/** Where a bag stands in its resting range today, with the dates (#52). The hub decides it. */
export function bagStatus(bag, language = DEFAULT_LANGUAGE) {
  if (!["resting", "ready", "past"].includes(bag.status)) {
    return t(language, bag.roast_date ? "beans.status_no_range" : "beans.status_no_roast");
  }
  return t(language, `beans.status_${bag.status}`, {
    from: plainDay(bag.ready_from, language),
    to: plainDay(bag.ready_until, language),
  });
}

/**
 * Put a page in `language`: `lang` and `dir` on <html>, the title, and every
 * element marked `data-i18n` (its text) or `data-i18n-label` (its aria-label).
 */
export function applyLanguage(doc, language) {
  const lang = pickLanguage(language);
  const root = doc.documentElement;
  if (root) {
    root.lang = lang;
    root.dir = direction(lang);
  }
  if ("title" in doc) doc.title = t(lang, "brand");
  const marked = typeof doc.querySelectorAll === "function" ? doc.querySelectorAll("[data-i18n]") : [];
  for (const element of marked) element.textContent = t(lang, element.dataset.i18n);
  const labelled =
    typeof doc.querySelectorAll === "function" ? doc.querySelectorAll("[data-i18n-label]") : [];
  for (const element of labelled) element.setAttribute("aria-label", t(lang, element.dataset.i18nLabel));
  return lang;
}
