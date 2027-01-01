import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class SplashTest {
    static SplashTest current;
    static String match;
    static final List<String> tried = new ArrayList<>();
    static final List<String> logs = new ArrayList<>();
    static final InputStream STREAM = new ByteArrayInputStream(new byte[0]);
    public int smallestScreenWidthDp, orientation, densityDpi;

    public static SplashTest getApplication() { return current; }
    public SplashTest getResources() { return this; }
    public SplashTest getConfiguration() { return this; }
    public SplashTest getDisplayMetrics() { return this; }
    public static InputStream getAsset(String name) {
        tried.add(name);
        return name.equals(match) ? STREAM : null;
    }
    public static int i(String tag, String msg) {
        logs.add(tag + ":" + msg);
        return 0;
    }

    private static List<String> expected(int sw, int orient, int dpi) {
        boolean tablet = sw >= 600;
        boolean landscape = orient == 2;
        boolean hidpi = dpi > 160;
        if (landscape) {
            return hidpi
                ? Arrays.asList("Default-Landscape@2x~ipad.png", "Default-Landscape~ipad.png",
                                "Default-568h@2x.png", "Default-568h.png")
                : Arrays.asList("Default-Landscape~ipad.png", "Default-Landscape@2x~ipad.png",
                                "Default-568h@2x.png", "Default-568h.png");
        }
        if (tablet) {
            return hidpi
                ? Arrays.asList("Default-Portrait@2x~ipad.png", "Default-Portrait~ipad.png",
                                "Default@2x.png", "Default.png")
                : Arrays.asList("Default-Portrait~ipad.png", "Default-Portrait@2x~ipad.png",
                                "Default.png", "Default@2x.png");
        }
        return hidpi
            ? Arrays.asList("Default-568h@2x.png", "Default-568h.png", "Default@2x.png", "Default.png")
            : Arrays.asList("Default-568h.png", "Default-568h@2x.png", "Default.png", "Default@2x.png");
    }

    public static void main(String[] args) throws Exception {
        Method select = Splash.class.getDeclaredMethod("getSplashScreen");
        select.setAccessible(true);
        Field chosen = Splash.class.getDeclaredField("sChosen");
        chosen.setAccessible(true);
        for (int sw : new int[]{360, 599, 600, 800}) {
            for (int orient : new int[]{1, 2}) {
                for (int dpi : new int[]{120, 160, 161, 320}) {
                    current = new SplashTest();
                    current.smallestScreenWidthDp = sw;
                    current.orientation = orient;
                    current.densityDpi = dpi;
                    List<String> order = expected(sw, orient, dpi);
                    for (int idx = 0; idx <= order.size(); idx++) {
                        tried.clear();
                        logs.clear();
                        chosen.set(null, "prev.png");
                        match = idx < order.size() ? order.get(idx) : null;
                        InputStream got = (InputStream) select.invoke(null);
                        if (match == null) {
                            assert got == null;
                            assert tried.equals(order);
                            assert "prev.png".equals(chosen.get(null));
                            assert logs.isEmpty();
                        } else {
                            assert got == STREAM;
                            assert tried.equals(order.subList(0, idx + 1));
                            assert match.equals(chosen.get(null));
                            assert logs.equals(Arrays.asList("SPLASHFIX:" + match));
                        }
                    }
                }
            }
        }
    }
}
