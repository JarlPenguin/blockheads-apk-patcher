package patches.webview;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Rect;
import android.os.Build;
import android.view.DisplayCutout;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager.LayoutParams;
import android.widget.Button;
import android.widget.RelativeLayout;
import java.util.Collections;
import java.util.List;

public final class PageInsets {
    private PageInsets() {}

    public static void install(Activity activity, View page) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) Api30.install(activity.getWindow(), page);
    }

    // Isolate API 28-30 references from API 21-29 verifiers.
    private static final class Api30 implements View.OnApplyWindowInsetsListener {
        private final ViewGroup page;
        private List<Rect> cutouts = Collections.emptyList();

        private Api30(ViewGroup page) { this.page = page; }

        static void install(Window window, View page) {
            LayoutParams attrs = window.getAttributes();
            attrs.layoutInDisplayCutoutMode = LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            window.setAttributes(attrs);
            window.setDecorFitsSystemWindows(false);
            window.setNavigationBarColor(Color.TRANSPARENT);
            Api30 state = new Api30((ViewGroup) page);
            page.setOnApplyWindowInsetsListener(state);
            // Wait until layout finishes: changing a margin inside the page's own
            // onLayout can lose the request to lay out the editor again.
            page.getViewTreeObserver().addOnGlobalLayoutListener(state::positionButtons);
        }

        @Override public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
            DisplayCutout cutout = insets.getDisplayCutout();
            cutouts = cutout != null ? cutout.getBoundingRects() : Collections.emptyList();
            int ime = insets.getInsets(WindowInsets.Type.ime()).bottom;
            v.setPadding(0, 0, 0, ime);
            positionButtons();
            return insets.inset(0, 0, 0, ime);
        }

        private void positionButtons() {
            int width = page.getWidth(), height = page.getHeight();
            if (width <= 0 || height <= 0) return;
            int count = page.getChildCount(), n = 0;
            Button[] buttons = new Button[count];
            int[] dx = new int[count];
            int maxLeft = 0, minRight = width, maxH = 0;
            // All direct Button children in this activity are the four zero-margin top corner buttons.
            for (int i = 0; i < count; i++) {
                View child = page.getChildAt(i);
                if (!(child instanceof Button) || child.getWidth() <= 0 || child.getHeight() <= 0) continue;
                Button b = (Button) child;
                boolean left = ((RelativeLayout.LayoutParams) b.getLayoutParams())
                        .getRule(RelativeLayout.ALIGN_PARENT_LEFT) != 0;
                int l = b.getLeft(), r = b.getRight(), h = b.getHeight();
                int shift = horizontalShift(l, r, h, left);
                buttons[n] = b;
                dx[n++] = shift;
                if (left) maxLeft = Math.max(maxLeft, r + shift);
                else minRight = Math.min(minRight, l + shift);
                maxH = Math.max(maxH, h);
            }
            // Narrow fallback: if left and right buttons would cross (or clip), clear horizontal
            // shift and drop the row via topMargin so CANCEL keeps EditText (BELOW CANCEL) underneath.
            boolean narrow = maxLeft > minRight;
            int top = narrow ? rowTopMargin(buttons, n, height, maxH) : 0;
            for (int i = 0; i < n; i++) {
                buttons[i].setTranslationX(narrow ? 0 : dx[i]);
                RelativeLayout.LayoutParams lp = (RelativeLayout.LayoutParams) buttons[i].getLayoutParams();
                if (lp.topMargin != top) {
                    lp.topMargin = top;
                    buttons[i].setLayoutParams(lp);
                }
            }
        }

        private int horizontalShift(int l, int r, int h, boolean left) {
            for (int x = l, w = r - l;;) {
                int next = x;
                for (Rect c : cutouts) {
                    if (!c.isEmpty() && c.intersects(x, 0, x + w, h)) {
                        next = left ? Math.max(next, c.right) : Math.min(next, c.left - w);
                    }
                }
                if (next == x) return x - l;
                x = next;
            }
        }

        private int rowTopMargin(Button[] buttons, int n, int height, int maxH) {
            for (int y = 0;;) {
                int next = y;
                for (int i = 0; i < n; i++) {
                    Button b = buttons[i];
                    for (Rect c : cutouts) {
                        if (!c.isEmpty() && c.intersects(b.getLeft(), y, b.getRight(), y + b.getHeight())) {
                            next = Math.max(next, c.bottom);
                        }
                    }
                }
                if (next == y) return y + maxH <= height ? y : 0;
                y = next;
            }
        }
    }
}
