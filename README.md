# Finjan

Finjan runs Hakim's xBloom Studio from a Raspberry Pi: a touchscreen, an iPhone web app, and later an AI barista called Gahwaji.

> **This repository is private and must never be published.**
> Finjan reuses code from projects that have no license or a paid tier (R-11, NFR-29). Do not make this repository public, fork it to a public account, or push its code anywhere public.

## The hub's four layers

| Folder | Layer | May import |
| --- | --- | --- |
| `src/finjan/driver` | Machine driver: all xBloom code, the one owner of the Bluetooth link | xbloom-py |
| `src/finjan/core` | Core actions and rules, and the local database | `finjan.driver` |
| `src/finjan/api` | HTTP API | `finjan.core` |
| `src/finjan/mcp` | MCP server (empty until stage 4) | `finjan.core` |
| `tests` | Tests | anything |

`src/finjan/main.py` is the entry point (`finjan-hub`) above the four layers: it only puts them together. `make layers` (and CI) fails if any import breaks these rules (NFR-24).

## Getting started

See [docs/setup.md](docs/setup.md). In short:

```sh
make install   # dependencies and the pre-commit secret scan
make check     # lint, format check, type check, layer check and tests
```

## The hub API

Every surface uses one API, under `/api/v1` (FR-48, NFR-25). Its OpenAPI document is [docs/api/openapi.json](docs/api/openapi.json); run `make openapi` after changing a route or a model. See [decision 0013](docs/decisions/0013-hub-api-v1.md).

## The Pi touchscreen

The hub serves a basic touchscreen at `/` for the Pi's 5-inch Touch Display 2: pick a synced recipe, tap Brew, see the result. It calls API v1 like any surface. See [docs/setup.md](docs/setup.md#the-pi-touchscreen) and [decision 0020](docs/decisions/0020-basic-pi-touchscreen.md).

## More

- [docs/decisions/](docs/decisions/): a short record of each design decision
- [CHANGELOG.md](CHANGELOG.md)
