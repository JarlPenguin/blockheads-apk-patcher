package patches.webview;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Rect;
import android.os.Bundle;
import android.view.DisplayCutout;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsets.Type;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.RelativeLayout;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, manifest = Config.NONE)
public class PageInsetsTest {
    public static class Host extends Activity {
        RelativeLayout page;
        View content;
        Button close, cancel, edit, done;
        EditText editText;
        Insets initialEditPadding;
        WindowInsets childInsets;

        @Override protected void onCreate(Bundle savedInstanceState) {
            super.onCreate(savedInstanceState);
            page = new RelativeLayout(this);
            content = new View(this);
            content.setOnApplyWindowInsetsListener((v, in) -> childInsets = in);
            page.addView(content, new RelativeLayout.LayoutParams(-1, -1));
            close = addButton("CLOSE", RelativeLayout.ALIGN_PARENT_LEFT, View.VISIBLE);
            cancel = addButton("CANCEL", RelativeLayout.ALIGN_PARENT_LEFT, View.INVISIBLE);
            cancel.setId(View.generateViewId());
            edit = addButton("EDIT", RelativeLayout.ALIGN_PARENT_RIGHT, View.VISIBLE);
            done = addButton("DONE", RelativeLayout.ALIGN_PARENT_RIGHT, View.INVISIBLE);
            editText = new EditText(this);
            initialEditPadding = pad(editText);
            RelativeLayout.LayoutParams editLp = new RelativeLayout.LayoutParams(-1, -1);
            editLp.addRule(RelativeLayout.BELOW, cancel.getId());
            page.addView(editText, editLp);
            page.addView(new ProgressBar(this), new RelativeLayout.LayoutParams(-2, -2));
            setContentView(page);
            PageInsets.install(this, page);
        }

        private Button addButton(String text, int rule, int visibility) {
            Button b = new Button(this);
            b.setText(text);
            b.setMinWidth(120);
            b.setMinHeight(48);
            b.setVisibility(visibility);
            RelativeLayout.LayoutParams lp = new RelativeLayout.LayoutParams(-2, -2);
            lp.addRule(rule);
            lp.addRule(RelativeLayout.ALIGN_PARENT_TOP);
            page.addView(b, lp);
            return b;
        }
    }

    private static Insets pad(View v) {
        return Insets.of(v.getPaddingLeft(), v.getPaddingTop(), v.getPaddingRight(), v.getPaddingBottom());
    }

    private static WindowInsets insets(DisplayCutout cutout, int ime) {
        WindowInsets.Builder b = new WindowInsets.Builder().setInsets(Type.ime(), Insets.of(0, 0, 0, ime));
        if (cutout != null) {
            b.setDisplayCutout(cutout).setInsets(Type.displayCutout(), Insets.of(cutout.getSafeInsetLeft(),
                    cutout.getSafeInsetTop(), cutout.getSafeInsetRight(), cutout.getSafeInsetBottom()));
        }
        return b.build();
    }

    private static void layout(View page, int w, int h) {
        page.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY));
        page.layout(0, 0, w, h);
        page.getViewTreeObserver().dispatchOnGlobalLayout();
    }

    private static void assertRow(Host h, float leftTx, float rightTx, int top) {
        Button[] row = {h.close, h.cancel, h.edit, h.done};
        float[] tx = {leftTx, leftTx, rightTx, rightTx};
        for (int i = 0; i < row.length; i++) {
            assertEquals(tx[i], row[i].getTranslationX(), 0f);
            assertEquals(0f, row[i].getTranslationY(), 0f);
            assertEquals(top, ((RelativeLayout.LayoutParams) row[i].getLayoutParams()).topMargin);
            assertEquals(top, row[i].getTop());
        }
    }

    private static void assertEditor(Host h, int width) {
        assertEquals(width, h.content.getWidth());
        assertEquals(width, h.editText.getWidth());
        assertEquals(h.initialEditPadding, pad(h.editText));
        RelativeLayout.LayoutParams lp = (RelativeLayout.LayoutParams) h.editText.getLayoutParams();
        assertEquals(0, lp.leftMargin | lp.topMargin | lp.rightMargin | lp.bottomMargin);
        for (Button b : new Button[] {h.close, h.cancel, h.edit, h.done}) {
            assertTrue(b.getHeight() > 0 && h.editText.getTop() >= b.getBottom());
        }
    }

    @Test public void shiftsCornersWithoutAccumulatingAndIgnoresOtherCutouts() {
        ActivityController<Host> c = Robolectric.buildActivity(Host.class).create();
        Host h = c.get();
        assertEquals(WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES,
                h.getWindow().getAttributes().layoutInDisplayCutoutMode);
        assertEquals(Color.TRANSPARENT, h.getWindow().getNavigationBarColor());

        DisplayCutout left = new DisplayCutout(Insets.of(88, 0, 0, 0), new Rect(0, 0, 88, 60), null, null, null);
        h.page.dispatchApplyWindowInsets(insets(left, 200));
        assertEquals(Insets.of(0, 0, 0, 200), pad(h.page));
        layout(h.page, 1080, 2400); // First measurement applies saved cutout.
        assertRow(h, 88f, 0f, 0);

        int width = Math.max(1080, Math.max(h.close.getWidth(), h.cancel.getWidth()) * 2
                + Math.max(h.edit.getWidth(), h.done.getWidth()) + 200);
        layout(h.page, width, 2400);
        h.page.dispatchApplyWindowInsets(insets(new DisplayCutout(Insets.of(0, 80, 0, 0),
                null, new Rect(width / 2 - 60, 0, width / 2 + 60, 80), null, null), 0));
        assertRow(h, 0f, 0f, 0);

        int below = Math.max(h.close.getBottom(), h.edit.getBottom()) + 100;
        h.page.dispatchApplyWindowInsets(insets(new DisplayCutout(Insets.of(80, 0, 96, 0),
                new Rect(0, below, 80, below + 80), null, new Rect(width - 96, below, width, below + 80), null), 0));
        assertRow(h, 0f, 0f, 0);

        DisplayCutout both = new DisplayCutout(Insets.of(88, 0, 96, 0),
                new Rect(0, 0, 88, 60), null, new Rect(width - 96, 0, width, 60), null);
        for (int i = 0; i < 3; i++) {
            h.page.dispatchApplyWindowInsets(insets(both, 0));
            h.page.forceLayout();
            layout(h.page, width, 2400);
            assertEquals(0, h.close.getLeft());
            assertEquals(width, h.edit.getRight());
            assertEquals(Insets.of(88, 0, 96, 0), h.childInsets.getInsets(Type.displayCutout()));
            assertRow(h, 88f, -96f, 0);
            assertEditor(h, width);
        }
        h.page.dispatchApplyWindowInsets(insets(null, 0));
        assertRow(h, 0f, 0f, 0);
        c.destroy();
    }

    @Test public void keepsEditorBelowButtonsOnNarrowWindowAndAppliesLiveIme() {
        ActivityController<Host> c = Robolectric.buildActivity(Host.class).setup();
        Host h = c.get();
        layout(h.page, 1080, 2400);
        int narrowW = Math.max(h.close.getWidth(), h.cancel.getWidth())
                + Math.max(h.edit.getWidth(), h.done.getWidth()) + 40;
        int wideW = Math.max(1080, narrowW + 200);
        layout(h.page, narrowW, 2400);

        // Right-only cutout on narrow window drops the whole row so EditText starts below EDIT/DONE too.
        DisplayCutout right = new DisplayCutout(Insets.of(0, 72, 88, 60),
                null, null, new Rect(narrowW - 88, 0, narrowW, 72), null);
        h.page.dispatchApplyWindowInsets(new WindowInsets.Builder().setDisplayCutout(right)
                .setInsets(Type.displayCutout(), Insets.of(0, 72, 88, 60))
                .setInsets(Type.navigationBars(), Insets.of(0, 0, 0, 140))
                .setInsets(Type.ime(), Insets.of(0, 0, 0, 100)).build());
        layout(h.page, narrowW, 2400);
        layout(h.page, narrowW, 2400);
        assertEquals(Insets.of(0, 0, 0, 100), pad(h.page));
        assertEquals(2300, h.content.getHeight());
        assertEquals(Insets.NONE, h.childInsets.getInsets(Type.ime()));
        assertEquals(Insets.of(0, 0, 0, 40), h.childInsets.getInsets(Type.navigationBars()));
        assertEquals(Insets.of(0, 72, 88, 0), h.childInsets.getInsets(Type.displayCutout()));
        assertRow(h, 0f, 0f, 72);
        assertFalse(h.cancel.isLayoutRequested());
        assertEditor(h, narrowW);

        // Widening restores horizontal shifting and clears topMargin.
        h.page.dispatchApplyWindowInsets(insets(new DisplayCutout(Insets.of(88, 0, 0, 0),
                new Rect(0, 0, 88, 60), null, null, null), 0));
        layout(h.page, wideW, 2400);
        layout(h.page, wideW, 2400);
        assertEquals(Insets.NONE, pad(h.page));
        assertEquals(2400, h.content.getHeight());
        assertRow(h, 88f, 0f, 0);
        assertFalse(h.cancel.isLayoutRequested());
        assertEditor(h, wideW);
        c.pause().stop().destroy();
    }
}
