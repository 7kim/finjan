# The approved design

Hakim approved this design for the phone and the Pi on 1 January 2027. These are the files of its interactive canvas, kept here so that every ticket can read the exact sizes, colours and words.

| File | What it shows |
| --- | --- |
| `Main.dc.html` | The Pi's screens, light |
| `PiDark.dc.html` | The Pi's screens, dark |
| `PhoneLight.dc.html` | The phone app, light |
| `PhoneDark.dc.html` | The phone app, dark |
| `DayAndNight.dc.html` | How the Pi changes between light and dark |
| `Plan.dc.html` | What is on the phone, and what stays on the Pi |
| `canvas.json` | Where each one sits on the canvas |

Read them as text: each file has the markup of every screen, then the script behind it. They don't run on their own, because the canvas's own script and two pictures aren't here. The recipes, cups and dates in them are made up. Nothing in Finjan loads these files.

Light is the palette Porcelain and dark is Ember. Finjan's copy of the colours is `web/src/theme.css` ([decision 0086](../decisions/0086-new-phone-app.md)).
