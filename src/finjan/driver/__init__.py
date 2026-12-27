"""Machine driver: all xBloom code lives here.

This is the only package that may import ``xbloom`` (xbloom-py) or Bluetooth
code, and only ``finjan.core`` may import this package.

- ``interface``: the driver interface the real machine and the simulator share
- ``xbloom_driver``: the xBloom Studio driver, the one owner of the Bluetooth link
- ``link``: the Bluetooth link on xbloom-py, the only module that touches Bluetooth,
  and the frames that load, start and stop a recipe
- ``recipe``: reads a recipe in Finjan's field names and turns it into the machine's
- ``brew_events``: turns the machine's notifications during a brew into brew events
- ``firmware``: the firmware check (NFR-07)
- ``events``: event fan-out to listeners
- ``refusals``: the machine's refusal codes
- ``simulator``: a simulated xBloom Studio for tests and the restore test (#10)
- ``shared``: finds the share id in an xBloom share link or share message (#45)
- ``xbloom_share``: reads a shared recipe from xBloom's share page, with no sign-in (#45)
"""
