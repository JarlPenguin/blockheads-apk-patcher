package moyai;

/** Run by tests/run.py. The welcome message as patches/fixes.c writes it, and back in its editor. */
class ScreenTest {
    static void same(String got, String want) {
        if (!got.equals(want)) throw new AssertionError("got [" + got + "], expected [" + want + "]");
    }

    public static void main(String[] a) {
        same(Screen.typed("&#161;Hola!<br/>a&#241;o &#128512; &#60;b&#62;"), "¡Hola!\naño 😀 <b>");
        for (String s : new String[] {"", "&", "&#", "&#;", "&#12", "&#x41;", "R&D; a", "&#99999999999;"}) same(Screen.typed(s), s);
        Screen.typed("&#9999999;"); // no such letter: anything but an exception
        same(Screen.shown("a\nb"), "a<br/>b");
        same(Screen.shown("<p>a\nb</p>"), "<p>a\nb</p>");
        System.out.println("ScreenTest: OK");
    }
}
