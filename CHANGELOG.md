# Changelog

All notable changes to Finjan are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Hub repo layout with four layers: driver, core, api and mcp (#8).
- Layer check that fails the build if anything but core imports the driver, if api or mcp import anything but core, or if xBloom code leaves the driver (#8).
- Local SQLite database with Alembic migrations and an empty baseline migration (#8).
- `make check`: ruff lint, ruff format check, mypy strict, layer check and pytest with 80% core coverage (#8).
- GitHub Actions CI running every check and a gitleaks secret scan on every push (#8).
- gitleaks secret scan before every commit via pre-commit (#8).
- xbloom-py pinned at 0.8.0 (#8).
- docs/setup.md and the first decision records (#8).
- Machine driver interface shared by the real machine and the simulator: connect, disconnect, status, load recipe, start, stop and events (#9).
- xBloom Studio driver that owns the one Bluetooth link, opens it only while something needs the machine and lets it go afterwards (#9).
- Firmware check on every connect: the version is logged, with a warning when it isn't V12.0D.500 (#9).
- A clear "held by another device" error when the xBloom app or another client holds the link (#9).
- Layer check: bleak stays in the driver, and inside the driver only the link module imports xbloom-py's Bluetooth code (#9).
- Simulated xBloom Studio behind the driver interface, so hub actions can be tested with no machine: standby, busy, off the standby screen, held by another device and low water (#10).
- The simulator refuses commands with the machine's own refusal codes and ends brews with the machine's own faults (#10).
- Brew events in the driver interface: grinder started and ran, watering started, pour number, weight, time left, finished, stopped, and error with a reason (#10).
- Scriptable simulator scenarios: settable firmware, scripted refusals, faults and actions at a pour, and the whole-bean path where water starts before the grinder runs (#10).
- A simulated link, so the real driver's connect, firmware check and held-link error run against the simulator (#10).
- The xBloom Studio driver loads a recipe and starts it as two separate steps, each returning once the machine has acknowledged it, and stops a running brew (#11).
- Refusals are read bit by bit and every reason is shown: off the standby screen asks to go back to standby (NFR-22), and short of water gives the water the recipe needs (NFR-23) (#11).
- The driver never sends a command twice by itself: a refusal or a missing answer is reported, and an unanswered start keeps no recipe for a second start (NFR-04) (#11).
- Brew events from the machine's own notifications: grinder ran, watering started, pour number with the recipe's target temperature, weight, an estimated time left, finished, stopped and error with the machine's reason (#11).
- Recipes reach the driver in Finjan's field names from #12; a recipe with bypass water is refused until the driver can send it (#11).
- The simulated link carries load, start and stop, and sends the machine's notifications, so the real driver's brew runs end to end against the simulator; the simulator can leave a command unanswered (#11).
