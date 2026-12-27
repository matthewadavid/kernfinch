# Lantern Tide regression fixture

A cut-down copy of the "Lantern Tide" stress book. The text, design and pins are
the full book's; every picture is a small placeholder with the original's
proportions, so the book paginates exactly as the full-resolution version does
(52 pages). `tests/test_stress.py` builds it and checks every page, so a change
to any special layout (cast, tide clock, deed, cards, map spread, panels,
statblocks, handouts) shows up as a test failure.

If a deliberate layout change moves pages, update `PAGES` in the test after
checking the new proof by eye.
