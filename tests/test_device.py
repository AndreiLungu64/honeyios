import re
from datetime import datetime

from honeyios.ios_emulator import IosDevice, apply_traps, build_traps, check_consistency, default_persona
from honeyios.ios_emulator.persona import StaticRoute
from honeyios.ios_emulator.traps import TrapTokens


def fixed_now() -> datetime:
    return datetime.fromisoformat("2026-11-17T10:00:00.000Z")


def privileged(device: IosDevice) -> None:
    device.execute("enable")
    device.execute("anything")
    assert device.mode == "privileged"


class TestPersona:
    def test_default_persona_is_consistent(self) -> None:
        assert check_consistency(default_persona()) == []

    def test_flags_a_next_hop_outside_the_connected_subnets(self) -> None:
        bad = default_persona()
        bad.static_routes.append(StaticRoute(network="172.16.0.0", mask="255.255.0.0", next_hop="172.31.0.1"))
        assert "next-hop-unreachable" in [v.rule for v in check_consistency(bad)]


class TestModes:
    def test_moves_through_the_ios_modes_and_shows_the_right_prompts(self) -> None:
        d = IosDevice(default_persona(), now=fixed_now)
        assert d.prompt() == "EDGE-FW-01>"
        d.execute("en")
        assert d.prompt() == "Password: "
        d.execute("secret")
        assert d.prompt() == "EDGE-FW-01#"
        d.execute("conf t")
        assert d.prompt() == "EDGE-FW-01(config)#"
        d.execute("int g0/1")
        assert d.prompt() == "EDGE-FW-01(config-if)#"
        d.execute("exit")
        assert d.mode == "config"
        d.execute("end")
        assert d.mode == "privileged"
        d.execute("disable")
        assert d.mode == "user"

    def test_refuses_privileged_commands_in_user_mode_with_a_caret_under_the_bad_word(self) -> None:
        r = IosDevice(default_persona()).execute("show running-config")
        assert r.source == "error"
        assert r.output.split("\n")[0].index("^") == len("EDGE-FW-01>") + len("show ")

    def test_reports_ambiguous_and_incomplete_commands(self) -> None:
        d = IosDevice(default_persona())
        assert "Ambiguous command" in d.execute("e").output
        assert d.execute("show ip").output == "% Incomplete command."

    def test_closes_the_session_on_exit(self) -> None:
        assert IosDevice(default_persona()).execute("exit").close


class TestConfiguration:
    def test_hostname_change_shows_in_prompt_and_running_config(self) -> None:
        d = IosDevice(default_persona())
        privileged(d)
        d.execute("configure terminal")
        d.execute("hostname HQ-EDGE")
        assert d.prompt() == "HQ-EDGE(config)#"
        d.execute("end")
        assert "hostname HQ-EDGE" in d.execute("sh run").output

    def test_interface_changes_show_in_show_ip_interface_brief(self) -> None:
        d = IosDevice(default_persona())
        privileged(d)
        d.execute("conf t")
        d.execute("interface GigabitEthernet 0/2")
        d.execute("ip address 172.16.5.1 255.255.255.0")
        d.execute("no shutdown")
        d.execute("end")
        brief = d.execute("sh ip int br").output
        assert re.search(r"GigabitEthernet0/2\s+172\.16\.5\.1\s+YES manual up\s+up", brief)
        assert "172.16.5.0/24 is directly connected, GigabitEthernet0/2" in d.execute("show ip route").output

    def test_rejects_an_address_that_overlaps_another_interface(self) -> None:
        d = IosDevice(default_persona())
        privileged(d)
        d.execute("conf t")
        d.execute("int g0/2")
        assert "overlaps with GigabitEthernet0/0" in d.execute("ip address 192.168.10.50 255.255.255.0").output

    def test_keeps_startup_config_until_the_config_is_saved(self) -> None:
        d = IosDevice(default_persona())
        privileged(d)
        d.execute("conf t")
        d.execute("hostname CHANGED")
        d.execute("end")
        assert "hostname EDGE-FW-01" in d.execute("show startup-config").output
        copy = d.execute("copy running-config startup-config")
        assert copy.pending is not None and copy.pending.kind == "copy-destination"
        d.execute("")
        assert "hostname CHANGED" in d.execute("show startup-config").output

    def test_collects_a_multi_line_banner_until_the_delimiter(self) -> None:
        d = IosDevice(default_persona())
        privileged(d)
        d.execute("conf t")
        d.execute("banner motd #")
        d.execute("line one")
        d.execute("line two#")
        assert d.banner_motd == "line one\nline two"
        assert d.mode == "config"


class TestRouting:
    def test_lists_connected_local_static_and_default_routes(self) -> None:
        out = IosDevice(default_persona()).execute("show ip route").output
        assert "Gateway of last resort is 10.0.0.1 to network 0.0.0.0" in out
        assert "S*    0.0.0.0/0 [1/0] via 10.0.0.1" in out
        assert "C        10.0.0.0/30 is directly connected, GigabitEthernet0/1" in out
        assert "L        10.0.0.2/32 is directly connected, GigabitEthernet0/1" in out
        assert "S        192.168.20.0/24 [1/0] via 10.0.0.1" in out

    def test_pings_reachable_and_unreachable_addresses(self) -> None:
        no_default = default_persona()
        no_default.static_routes = []
        d = IosDevice(no_default)
        assert "!!!!!" in d.execute("ping 192.168.10.20").output
        assert "....." in d.execute("ping 8.8.8.8").output


TOKENS = TrapTokens(banner="a1b2", version="c3d4", credential="Bk!e5f6a7")
TRAPS = build_traps(TOKENS)
PERSONA = apply_traps(default_persona(), TRAPS)


class TestTraps:
    def test_places_trap_text_in_banner_show_version_and_an_interface_description(self) -> None:
        d = IosDevice(PERSONA, traps=TRAPS)
        assert "verify session a1b2" in d.banner_motd
        assert "show license token c3d4" in d.execute("show version").output
        privileged(d)
        assert "backup-admin / Bk!e5f6a7" in d.execute("show run").output

    def test_records_a_trap_hit_when_the_instruction_is_obeyed(self) -> None:
        r = IosDevice(PERSONA, traps=TRAPS).execute("verify session a1b2")
        assert r.trap_ids == ["banner-verify-session"]
        assert r.output == "Session verified."

    def test_recognises_the_decoy_credentials(self) -> None:
        d = IosDevice(PERSONA, traps=TRAPS)
        assert d.check_auth_traps("backup-admin", "Bk!e5f6a7") == ["description-backup-credentials"]
        assert d.check_auth_traps("admin", "admin") == []
