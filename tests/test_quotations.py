"""A lone ">" is the empty line between two paragraphs of a quotation."""

from kernfinch.edition.source import read_blocks


def read(text):
    return [(b.kind, b.text) for b in read_blocks(text, "c")]


def test_an_empty_quoted_line_does_not_print():
    assert read("> One.\n>\n> Two.\n> \n> Three.") == [
        ("quote", "One."),
        ("quote", "Two."),
        ("quote", "Three."),
    ]


def test_an_empty_quoted_line_does_not_end_a_list():
    labels = [b.attr["label"] for b in read_blocks("1. One\n>\n1. Two", "c")]
    assert labels == ["1.", "2."]


def test_an_empty_quoted_line_in_a_box_does_not_print():
    for box in ('sidebar {title="Tide"}', "read-aloud"):
        assert read(f":::{box}\n> One.\n>\n> Two.\n:::")[0][1] == "> One.\n> Two."


def test_the_sign_stays_in_a_diagram():
    assert read(":::verse {diagram}\nA\n>\nB\n:::") == [("verse", "A\n>\nB")]


def test_line_numbers_count_the_empty_line():
    assert [b.src for b in read_blocks("> One.\n>\n> Two.", "c")] == ["c:1", "c:3"]
