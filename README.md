# Visualizing Machine Learning with Probability and Linear Algebra

By Murshedul Arifeen. Draft, all rights reserved. Read it at <https://arifeendipto.github.io/draft_book/>.

`latex/` holds the book. Every push to `main` rebuilds the website and publishes it on GitHub Pages.

- To update the text, replace `latex/Chapter1.tex` (figures go in `latex/images` and `latex/Figures`, citations in `latex/bibliography.bib`).
- To publish only part of the chapter, set `LAST_SECTION` at the top of `build.py`.
- To build it on your own computer, run `python3 build.py` and serve `_site/`. It needs pandoc and poppler.
