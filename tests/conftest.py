"""What is different when these tests run on a Mac. What only a Mac can show is in tests/mac_desktop.py."""
import os
import sys
from pathlib import Path

import pytest

BUS = "reads windows through the accessibility bus of Linux"
OTHER = "how programs, files or sound work on Linux"
NOT_ON_A_MAC = {
    "ActionTest": BUS, "AstrayTest": BUS, "test_lead.WordsTest": BUS, "LandsTest": BUS, "StaleClickTest": BUS, "WakeTest": BUS, "PaneTest": BUS,
    "OldMenuTest": BUS, "CopySlipTest": BUS, "UnreadableBrowserTest": BUS, "ShareRefusedTest": BUS,
    "test_a_part_that_does_not_answer_costs_only_itself": BUS, "test_a_strip_across_the_window_is_no_dialog": BUS, "test_hidden_drop_downs_and_true_places": BUS,
    "test_a_link_from_firefox_is_asked_for_until_it_is_told": BUS, "test_a_window_behind_one_with_the_same_title_is_left_out": BUS,
    "OwnScopeTest": OTHER, "RealSwitch": OTHER, "SoundTest": OTHER, "test_battery": OTHER, "test_the_terminal_of_the_users_desktop": OTHER,
    "test_caps_lock_is_switched_off_while_typing_letters": OTHER, "test_chrome_is_chrome_and_gets_its_own_profile": OTHER,
    "test_only_a_file_or_an_address_goes_with_it": OTHER, "test_a_terminal_opens_large_enough": OTHER, "test_a_dollar_in_a_file_name": OTHER,
    "test_after_the_end_nobody_looks": "X11", "test_on_windows_there_is_no_time_for_a_picture_before_the_press": "Windows",
    "test_folders_with_other_names": "a Mac has no user-dirs.dirs", "test_a_name_that_is_not_utf8": "a Mac's disk takes no such names",
    "test_folders_nobody_may_write_in": "on a Mac such a folder cannot be renamed at all",
    "test_unlock_needs_the_key_and_the_pin_and_five_wrong_pins_switch_it_off": "macOS lets no program unlock the screen",
    "test_a_program_that_ends_without_a_window": "`open` always ends at once, whatever the program does",
}


def pytest_collection_modifyitems(items):
    if sys.platform != "darwin":
        return
    from tandem import awake, files
    pytest.exact = awake.exact_timers()       # as during a task
    files._trash_mac = files._trash_xdg       # the system's own trash belongs to the user and can only be looked into with a permission; tests/mac_desktop.py uses it
    files.trash_dir = lambda: Path(os.environ["XDG_DATA_HOME"]) / "Trash"
    for item in items:
        cls = item.cls.__name__ if item.cls else ""
        why = NOT_ON_A_MAC.get(item.name) or NOT_ON_A_MAC.get(cls) or NOT_ON_A_MAC.get(f"{item.module.__name__.rpartition('.')[2]}.{cls}")
        if why:
            item.add_marker(pytest.mark.skip(reason=why))
