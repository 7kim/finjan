"""Where a request may come from for the phone actions (#30, NFR-08, decision 0026).

The rules are here, in core, so every surface applies the same ones. The API
passes the address the request came from, as the server saw it.
"""

import ipaddress

from finjan.core.errors import NotOverTailscaleError, PiOnlyError

TAILNET = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)
"""The addresses Tailscale gives every device on a tailnet."""


def _address(host: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not host:
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def is_the_pi(host: str | None) -> bool:
    """True for a request from the Pi itself: its touchscreen, or a command run on it."""
    address = _address(host)
    return address is not None and address.is_loopback


def is_tailnet(host: str | None) -> bool:
    """True for a request that came over the tailnet."""
    address = _address(host)
    return address is not None and any(address in network for network in TAILNET)


def require_the_pi(host: str | None) -> None:
    """Raise :class:`~finjan.core.errors.PiOnlyError` unless the request is from the Pi."""
    if not is_the_pi(host):
        raise PiOnlyError


def require_phone_network(host: str | None) -> None:
    """Raise :class:`~finjan.core.errors.NotOverTailscaleError` unless the request came
    over the tailnet, or from the Pi itself (for trying the app on the hub's own machine)."""
    if not (is_tailnet(host) or is_the_pi(host)):
        raise NotOverTailscaleError
