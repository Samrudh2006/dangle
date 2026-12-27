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

The assets guard reads `git ls-files`, not the working tree, so a local `node_modules` or a
build directory is out of scope by construction - the tracked set is what ships. Every guard that
reads the filesystem should read the tracked set for the same reason.

`scripts/check_all.json` holds the self-test floor: the number of broken figures the self-test
proves today. Raising it is welcome; lowering it turns the build red. A floor of 2 means that page
asserts almost nothing about its own numbers, and that is worth knowing rather than hiding.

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

## 6. A guard that matches the wrong thing passes for the wrong reason

The first self-test run broke a section number and three guards accepted it, because they only
assert the figures they name. Narrow is not the same as absent, but a guard that matches markup,
or a number in a stylesheet, or a section label, is checking something other than the claim it
looks like it checks. Break a figure a reader can see, and if the guard does not notice, it is
guarding something else.

The other version of this: a renderer that writes its file during a "check" is not checking, it is
regenerating. `--check` should render to memory or a temp file and compare. Until it does, the
entry point reports which files the guards rewrote, and that is debt to name, not a resting state.

## 7. Every in-page anchor lands with its heading clear of anything sticky

A screenshot can show that something is wrong. It cannot say by how much, and a defect reported
without a number is a guess wearing evidence's clothes. loghawk's nav jumps were called "hidden
under the header" from a capture; measured, the heading was 5-6px clear - cramped, not hidden. The
fix that followed was right, but the size of the problem had to come from the boxes, not the
picture. Measure first, then look at the capture to see whether the measurement missed something.

A sticky header sits at `top:0` and an in-page nav click scrolls the target to the top of the
viewport, which is underneath it. Nothing overflows, the heading is in the DOM and visible to any
element check, and the reader still lands with the title flush against the header or behind it.
loghawk measured heading top 70-71px against a header bottom of 65px: not hidden, but no air at
all. `html{scroll-padding-top:77px}` (header height 65 + 12) puts it at 147-150px.

Measure it the way it fails - jump, then read both boxes:

```js
location.hash = "#measured";                       // then wait for the smooth scroll to settle
document.querySelector("#measured h2").getBoundingClientRect().top   // must be >= header bottom + 4
document.querySelector("header").getBoundingClientRect().bottom
```

Do it at 320, 390 and 1440, and do it for the section at the very bottom of the page too: a jump
to the last section is clamped by the document end, so its heading sits far down the viewport and
proves nothing about the others. Check the top-most targets, which are the ones that can land
under the header.

The same test catches a second sticky element: a bar that sticks at `top:var(--hud-top,0)` with
the variable never set slides under the header, and its own row is half hidden. Read the computed
`top`, not the CSS text, and confirm where the bar actually sticks:

```js
getComputedStyle(bar).top                                     // "65px", not "0px"
bar.getBoundingClientRect().top === header.getBoundingClientRect().bottom
```


### Settled: an animated SVG in a README does play on github.com

The question comes up every time a header animation is proposed, so it is answered here once. GitHub
serves README images through camo, and a camo-served SVG with SMIL or CSS animation inside it does
animate: verified on 27 Dec 2026 by opening the rendered README on github.com in a browser and
capturing it twice a second apart - the cursor in the header was at a different x in the second frame.
No GIF is needed. What is required is that the animation live inside the SVG (GitHub strips scripts)
and that a still frame still looks finished, because a reader may see exactly one frame of it.

## Also, each time

- The page's own guard must be green, and the guard must fail when the number it checks is
  deliberately broken. A guard that cannot fail is a test that does not exist.
- A number the page states that no committed file produces does not go on the page. Derive it,
  record it, or take it off.
- Render the section at 390 and 1440 with the first row parked under the sticky stack, and read
  the pixels. A DOM measurement cannot see a hairline crossing a glyph.
