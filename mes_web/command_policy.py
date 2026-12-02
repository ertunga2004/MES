from __future__ import annotations


def is_local_only_command(kind: str, value: str) -> bool:
    return kind == "preset" and value == "__reset_counts__"


def is_device_setting_write(value: str) -> bool:
    command = " ".join(value.casefold().split())
    return command.startswith(("speed", "servo", "s1", "s2", "s3", "s4")) or (
        command.startswith("cal") and command != "cal show"
    )
