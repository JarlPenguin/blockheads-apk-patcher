"""Adapt upstream display build copies for display=jarlpenguin."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCALE = ROOT / 'patches/jarlpenguin/display/scale.h'
ADAPTER = ROOT / 'patches/integration/display'
INPUTS = (
    SCALE,
    ADAPTER / 'measure.java.inc',
    ADAPTER / 'window.c.inc',
    ADAPTER / 'scale.c.inc',
)

JAVA_MEASURE = (
    b'        return new int[] {w, h, o, top, sides, bottom,'
    b' root.getResources().getDisplayMetrics().densityDpi};\n'
)
C_WINDOW = (
    b'typedef struct { int w, h, orientation, top, sides, bottom, dpi; } Window;'
    b'  /* pixels; as Screen.measure() gives it */\n'
)
C_SCALE = (
    b"/* The menus need 320 x 480 points, and from 415 on they become the tablet's, too small on a phone. */\n"
    b'static float scale_for(const Window *w) {\n'
    b'    float small = min(w->w, w->h), large = max(w->w, w->h), s = w->dpi / 160.0f;\n'
    b'    if (small / s < 600) s = max(s, small / 414);\n'
    b'    return min(s, min(small / 320, large / 480));\n'
    b'}\n'
)


def _replace_once(data, anchor, replacement, label):
    if data.count(anchor) != 1:
        raise ValueError(f'{label}: missing or ambiguous context')
    return data.replace(anchor, replacement, 1)


def adapt_c(source):
    source = _replace_once(source, C_WINDOW, (ADAPTER / 'window.c.inc').read_bytes(), 'display.c Window')
    return _replace_once(source, C_SCALE, (ADAPTER / 'scale.c.inc').read_bytes(), 'display.c scale_for')


def adapt_java(source):
    return _replace_once(source, JAVA_MEASURE, (ADAPTER / 'measure.java.inc').read_bytes(), 'Screen.java measure')
