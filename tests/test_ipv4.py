from honeyios.ios_emulator.ipv4 import (
    broadcast_of,
    format_ip,
    is_usable_host,
    mask_to_prefix,
    network_of,
    parse_ip,
    subnets_overlap,
)


def ip(text: str) -> int:
    value = parse_ip(text)
    assert value is not None
    return value


def test_parses_and_formats_addresses() -> None:
    assert format_ip(ip("192.168.10.1")) == "192.168.10.1"
    assert parse_ip("256.1.1.1") is None
    assert parse_ip("10.0.0") is None


def test_masks_to_prefix_lengths_and_rejects_non_contiguous_masks() -> None:
    assert mask_to_prefix(ip("255.255.255.0")) == 24
    assert mask_to_prefix(ip("255.255.255.252")) == 30
    assert mask_to_prefix(ip("0.0.0.0")) == 0
    assert mask_to_prefix(ip("255.0.255.0")) is None


def test_network_and_broadcast_addresses() -> None:
    assert format_ip(network_of(ip("10.0.0.2"), ip("255.255.255.252"))) == "10.0.0.0"
    assert format_ip(broadcast_of(ip("10.0.0.2"), ip("255.255.255.252"))) == "10.0.0.3"


def test_usable_hosts() -> None:
    m = ip("255.255.255.0")
    assert is_usable_host(ip("192.168.10.1"), m)
    assert not is_usable_host(ip("192.168.10.0"), m)
    assert not is_usable_host(ip("192.168.10.255"), m)


def test_overlapping_subnets() -> None:
    assert subnets_overlap(ip("10.0.0.0"), ip("255.0.0.0"), ip("10.1.0.0"), ip("255.255.0.0"))
    assert not subnets_overlap(ip("10.0.0.0"), ip("255.255.255.252"), ip("10.0.0.4"), ip("255.255.255.252"))
