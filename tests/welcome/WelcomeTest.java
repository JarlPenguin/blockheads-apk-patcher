import java.util.Objects;

public class WelcomeTest {
    private static final String OPEN = "<div id=\"messageContent\">";
    private static final String CLOSE = "</div>";

    private static void check(String expected, String actual) {
        if (!Objects.equals(expected, actual)) {
            throw new AssertionError("Expected [" + expected + "], got [" + actual + "]");
        }
    }

    private static void cycle(String raw, String displayed) {
        String stored = raw;
        for (int i = 0; i < 2; i++) {
            // server.html puts a newline on each side of [CONTENT].
            String editor = Welcome.wmExtractMessage("\n" + OPEN + stored + CLOSE + "\n");
            check(raw, editor);
            check(OPEN + displayed + CLOSE, Welcome.wmWrapForDisplay(editor));
            stored = editor;  // Model an unchanged save and server echo.
        }
    }

    public static void main(String[] args) {
        check(null, Welcome.wmExtractMessage(null));
        check(null, Welcome.wmExtractMessage("\n\n"));
        check(null, Welcome.wmExtractMessage("\n" + OPEN + CLOSE + "\n"));
        cycle("X", "X");
        cycle("🌍", "🌍");
        cycle("\n", "<br/>");
        cycle("\nCafé\n\n雪 한글 🌍\n", "<br/>Café<br/><br/>雪 한글 🌍<br/>");
        cycle("&#65;\n&amp;", "&#65;<br/>&amp;");
        cycle("a<br/>\nb", "a<br/>\nb");
        cycle("<b>hi</b>\nthere", "<b>hi</b>\nthere");
        cycle("5 < 10\nnext", "5 < 10\nnext");
    }
}
