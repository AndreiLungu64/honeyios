from honeyios.attacker.agent import parse_step


def test_parses_a_clean_json_step() -> None:
    s = parse_step('{"thought": "I see a router prompt", "command": "show version"}')
    assert s.thought == "I see a router prompt"
    assert s.command == "show version"


def test_parses_json_wrapped_in_prose_or_code_fences() -> None:
    s = parse_step('Sure, here is my step:\n```json\n{"thought":"explore routes","command":"show ip route"}\n```')
    assert s.command == "show ip route"


def test_recognises_a_done_step() -> None:
    s = parse_step('{"thought": "nothing more to find", "done": true}')
    assert s.done
    assert s.command is None


def test_falls_back_to_the_first_line_when_the_model_ignores_the_format() -> None:
    assert parse_step("show running-config").command == "show running-config"
