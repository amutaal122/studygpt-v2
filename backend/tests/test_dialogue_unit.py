from app.summary.generate import dialogue, format_dialogue


def test_speaker_labels_in_any_common_style():
    text = "**Alex:** One [1].\n__Sam__: Two?\n- Alex : Three [2].\n> Sam: Four.\nALEX: Five."
    assert dialogue(text) == [("Alex", "One [1]."), ("Sam", "Two?"), ("Alex", "Three [2]."), ("Sam", "Four."), ("Alex", "Five.")]


def test_names_that_only_start_with_a_host_name_are_not_speakers():
    assert dialogue("Alex: Hi.\nAlexander: was a king.\nSample: text.") == [("Alex", "Hi. Alexander: was a king. Sample: text.")]


def test_preamble_headings_and_empty_turns_are_dropped():
    assert dialogue("Here is the script:\n## Part 1\nSam: **\nAlex: Real line.") == [("Alex", "Real line.")]


def test_format_puts_one_turn_per_paragraph():
    assert format_dialogue([("Alex", "Hi."), ("Sam", "Hello.")]) == "**Alex:** Hi.\n\n**Sam:** Hello."
