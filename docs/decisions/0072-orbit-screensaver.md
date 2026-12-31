# 0072: Celestial Orbit is the screensaver, and the first touch plays First Roast

- Status: Accepted
- Date: 31 Dec 2026
- Asked for by Hakim after #225. Changes decision 0063's plain clock and decision 0071, which kept the animation to the start.

## Decision

- **After 2 minutes with no touch, Celestial Orbit goes round and round** until a touch or a brew. When it appears and when it stays away are as in decision 0063.
- **The clock, the beans left and the next brew stay on it**, in the artwork's own colours, where the startup animation names a coffee.
- **The first touch plays First Roast once**, five seconds at most, then the names. A second tap skips it. The link to the machine opens at the first touch, so the machine connects meanwhile. A brew that starts goes straight to its live screen.
- **The loop is its own file**, `orbit.mp4`: 1.0 to 5.0 s of the clip, with its last 0.8 s melting into its beginning so no jump shows. It plays at half speed, which is calmer and less work for a Pi that shows it all day.
- **When the loop can't play, or with reduced motion on**, the clip's last picture stays still behind the clock.
- The picture moves a few pixels every minute, so no edge stays lit in one place.
