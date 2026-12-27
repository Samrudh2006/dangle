# Page checklist

## 0. Run the one command first

```
python3 scripts/check_all.py            # every guard this repo has, enumerated not listed
python3 scripts/check_all.py --self-test  # prove a guard still fails when a number is broken
```

`check_all.py` finds every `scripts/check_*.py` and every `bench/check_*.py`, runs any
`render_*.py` that knows a `--check` mode, then runs the suite. A guard added later is picked
up without editing it. If it prints "all guards pass" and the self-test passes, the rest of this
file is about what the guards cannot see.

Run it in a clean checkout: a local `node_modules` will trip the assets guard in repositories
that scan the working tree.

Five defects found on these pages were invisible to a DOM check and obvious in pixels or in a
flattened text. Run this before saying a page is done. Every step is a command, not an opinion.

## 1. Flatten the page to text before matching a number

A guard that reads markup misses a figure split by a tag. overmatch's page said
`27<small> of 18,537 rules</small>` and its guard matched the raw HTML, so the number drifted
from the record for three days and the check stayed green.

```python
text = re.sub(r"<[^>]+>", " ", page)   # then match the number in text, not in page
```

## 2. Look for what is drawn over the text, not only for what clips it

chainfish drew a 1px section hairline at `left:21px` while `.wrap` padding is 20px, so the line
crossed the first character of every body and mono line. Headings survived, paragraphs did not.
Nothing in the DOM reported an overflow.

```js
getComputedStyle(section, "::before").left   // pseudo-elements are drawn too
```

## 3. Check the widest unbreakable string

A 64-character root hash with no space in it pushed dastavej's document to 563px on a 390px
screen. One `overflow-wrap: anywhere` on the line that prints it fixed it.

```js
document.documentElement.scrollWidth === document.documentElement.clientWidth  // at 320, 360, 390, 768, 1440
```

## 4. Measure the narrowest column against the longest sentence it must hold

ioctrace's number rows left 126px for a sentence whose source path needs 164px, so the section
scrolled sideways on every phone. A figure column and its text have to be measured together, at
the narrowest width, before the layout is called done.

## 5. A table inside a panel with `overflow:hidden` is a clipped table

dastavej's demo manifest lost its hash columns on a phone because the panel hid the overflow
instead of scrolling it. `overflow-x: auto` on the panel keeps the columns reachable.

## Also, each time

- The page's own guard must be green, and the guard must fail when the number it checks is
  deliberately broken. A guard that cannot fail is a test that does not exist.
- A number the page states that no committed file produces does not go on the page. Derive it,
  record it, or take it off.
- Render the section at 390 and 1440 with the first row parked under the sticky stack, and read
  the pixels. A DOM measurement cannot see a hairline crossing a glyph.
