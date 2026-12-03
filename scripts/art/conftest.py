"""Test-run hygiene for the scripts/art suite.

`python -m pytest scripts/art/tests` imports the modules under scripts/art, and CPython
caches their bytecode in scripts/art/__pycache__ and scripts/art/tests/__pycache__.
That litter breaks the repo's own source greps: AC-6 of GUL-2601 checks that no copy of
the quantiser or of the set-1 palette lives in scripts/art, and the test module itself
builds those strings by concatenation ("def " + "quantise") - which CPython folds into a
single constant, so the compiled test file matches the very grep that is looking for a
copy. The grep is right, the bytecode is noise.

So: do not write bytecode for this suite. Nothing else is configured here - the suite
stays runnable from a plain `uv run pytest scripts/art/tests`, on any interpreter.
"""

import sys

sys.dont_write_bytecode = True
