package moyai;

import android.app.Activity;
import android.content.Context;
import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.graphics.Point;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.util.Log;
import android.view.Choreographer;
import android.view.Display;
import android.view.DisplayCutout;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.webkit.WebView;
import android.widget.Button;

import java.util.concurrent.Semaphore;

/** The game fills its whole window, also around the camera. patches/display.c asks here what that window is like. */
public final class Screen {
    static Activity game;
    private static View root;
    private static Choreographer refresh;

    /** At the start, with the view that holds everything else. */
    public static void start(Activity a, View v) {
        game = a;
        root = v;
        refresh = Choreographer.getInstance();
        cover(a.getWindow());
        fast(a.getWindow());
        // from one side to the other the size is the same, and without this nobody would look again
        ((DisplayManager) a.getSystemService(Context.DISPLAY_SERVICE)).registerDisplayListener(new DisplayManager.DisplayListener() {
            @Override public void onDisplayAdded(int id) {}
            @Override public void onDisplayRemoved(int id) {}
            @Override public void onDisplayChanged(int id) { root.requestLayout(); }
        }, null);
    }

    /** Without this Android leaves a black strip where the camera is. */
    public static void cover(Window w) {
        if (Build.VERSION.SDK_INT < 28) return;
        WindowManager.LayoutParams p = w.getAttributes();
        p.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        w.setAttributes(p);
    }

    /** The screen's fastest mode at this resolution, up to 120 a second. */
    private static void fast(Window w) {
        Display d = w.getWindowManager().getDefaultDisplay();
        Display.Mode now = d.getMode(), best = null;
        for (Display.Mode m : d.getSupportedModes()) {
            if (m.getPhysicalWidth() != now.getPhysicalWidth() || m.getPhysicalHeight() != now.getPhysicalHeight() || m.getRefreshRate() > 121) continue;
            if (best == null || m.getRefreshRate() > best.getRefreshRate()) best = m;
        }
        if (best == null) return;
        WindowManager.LayoutParams p = w.getAttributes();
        p.preferredDisplayModeId = best.getModeId();
        w.setAttributes(p);
    }

    /** Since Android 15 a game gets 60 unless it asks for more. */
    public static void surface(SurfaceHolder h) {
        if (Build.VERSION.SDK_INT >= 30 && h.getSurface().isValid()) h.getSurface().setFrameRate(120, Surface.FRAME_RATE_COMPATIBILITY_DEFAULT);
    }

    private static final Semaphore shown = new Semaphore(0);
    private static final Choreographer.FrameCallback FRAME = t -> { at = t; shown.release(); };
    private static volatile long at;
    private static long last;

    /** Waits for the screen's next refresh, leaving out those that come faster than 120 a second. For patches/frames.c, from its thread. */
    public static void frame() {
        do {
            refresh.postFrameCallback(FRAME);
            shown.acquireUninterruptibly();
        } while (at - last < 7_900_000 && at >= last);
        last = at;
    }

    private static native void answer();
    static native boolean online();

    /** Over and over while there is nothing to draw on, as when a photo is being chosen: the server drops who doesn't answer for a few seconds. */
    public static void idle() {
        try {
            answer();
        } catch (UnsatisfiedLinkError e) { // frames isn't in
        }
    }

    /** Pixels: width, height, orientation as iOS numbers it, margins of the camera (top, sides, bottom), and dots per inch. */
    public static int[] measure() {
        Display d = game.getWindowManager().getDefaultDisplay();
        int w = root.getWidth(), h = root.getHeight(), r = d.getRotation(), top = 0, sides = 0, bottom = 0;
        if (w == 0 || h == 0) { // not laid out yet
            if (Build.VERSION.SDK_INT >= 30) {
                Rect b = game.getWindowManager().getCurrentWindowMetrics().getBounds();
                w = b.width();
                h = b.height();
            } else {
                Point p = new Point();
                d.getRealSize(p);
                w = p.x;
                h = p.y;
            }
        }
        // in a split window Android already keeps the camera out
        if (Build.VERSION.SDK_INT >= 28 && !game.isInMultiWindowMode()) {
            WindowInsets i = root.getRootWindowInsets();
            DisplayCutout c = i == null ? null : i.getDisplayCutout();
            if (c != null) {
                top = c.getSafeInsetTop();
                sides = Math.max(c.getSafeInsetLeft(), c.getSafeInsetRight()); // the same on both sides, like an iPhone
                bottom = c.getSafeInsetBottom();
            }
        }
        int o = h >= w ? (r == Surface.ROTATION_180 ? 2 : 1) : (r == Surface.ROTATION_0 || r == Surface.ROTATION_90 ? 3 : 4);
        return new int[] {w, h, o, top, sides, bottom, root.getResources().getDisplayMetrics().densityDpi};
    }

    public static int width() { return measure()[0]; }
    public static int height() { return measure()[1]; }

    /** The game's own setting, and its messages, lock the rotation. */
    public static void turns(boolean yes) {
        game.runOnUiThread(() -> game.setRequestedOrientation(yes ? ActivityInfo.SCREEN_ORIENTATION_SENSOR : ActivityInfo.SCREEN_ORIENTATION_LOCKED));
    }

    /** The welcome page, a web page with buttons over it: returns its HTML with the room to leave on top. */
    public static String page(Activity a, String html) {
        if (Build.VERSION.SDK_INT < 30) return html; // older ones can't keep the editor above the keyboard this way
        int[] m = measure();
        Window w = a.getWindow();
        cover(w);
        w.setDecorFitsSystemWindows(false);
        w.setNavigationBarColor(Color.TRANSPARENT);
        ViewGroup page = (ViewGroup) ((ViewGroup) a.findViewById(android.R.id.content)).getChildAt(0);
        for (int i = 0; i < page.getChildCount(); i++) {
            if (!(page.getChildAt(i) instanceof Button)) continue;
            ViewGroup.MarginLayoutParams p = (ViewGroup.MarginLayoutParams) page.getChildAt(i).getLayoutParams();
            p.setMargins(m[4], m[3], m[4], 0);
        }
        page.setOnApplyWindowInsetsListener((v, i) -> {
            v.setPadding(0, 0, 0, i.getInsets(WindowInsets.Type.ime()).bottom);
            return i;
        });
        return html + "<style>html{padding-top:" + Math.round(m[3] / a.getResources().getDisplayMetrics().density) + "px}</style>";
    }

    /** The welcome message as typed, for its editor: patches/fixes.c wrote it as HTML. */
    public static String typed(String html) {
        StringBuilder b = new StringBuilder();
        String s = html.replace("<br/>", "\n");
        for (int i = 0; i < s.length(); i++) {
            int end = s.startsWith("&#", i) ? s.indexOf(';', i) : -1;
            if (end > i + 2 && end < i + 10 && s.substring(i + 2, end).matches("\\d+")) {
                b.appendCodePoint(Math.min(Integer.parseInt(s.substring(i + 2, end)), Character.MAX_CODE_POINT));
                i = end;
            } else b.append(s.charAt(i));
        }
        return b.toString();
    }

    /** And the other way, to show what was just typed. */
    public static String shown(String typed) {
        return typed.contains("<br") || typed.contains("<p") || typed.contains("<div") ? typed : typed.replace("\n", "<br/>");
    }

    /** Android closed the web page's process to get memory back: without this it closes the game as well. */
    public static boolean gone(WebView v) {
        if (v.getContext() instanceof Activity && v.getContext() != game) ((Activity) v.getContext()).finish();
        else if (v.getParent() instanceof ViewGroup) ((ViewGroup) v.getParent()).removeView(v);
        return true;
    }

    /** The fixes for the native side, once the game's libraries are in. The last one moves the rows of a menu lan adds to. */
    public static void fixes() {
        for (String s : new String[] {"display", "frames", "fixes", "lan", "drawfix", "exportworld"}) {
            try {
                System.loadLibrary(s);
            } catch (UnsatisfiedLinkError e) { // better the game with one bug than no game
                Log.e("moyai", s, e);
            }
        }
    }
}
