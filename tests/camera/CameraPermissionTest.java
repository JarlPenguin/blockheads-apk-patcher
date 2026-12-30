package patches.camera;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.os.Looper;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.shadows.ShadowAlertDialog;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=35, manifest=Config.NONE)
public class CameraPermissionTest {
    static final String WRITE = "android.permission.WRITE_EXTERNAL_STORAGE";
    static int requests, responses;
    static boolean explain, granted, last, fail;

    public static class Host extends Activity {
        public int checkSelfPermission(String name) {
            return WRITE.equals(name) ? (granted ? 0 : -1) : super.checkSelfPermission(name);
        }
        public boolean shouldShowRequestPermissionRationale(String name) { return explain; }
        // Intercept the framework's outgoing Fragment permission intent.
        @Override public void startActivityForResult(String who, Intent intent, int code, Bundle options) {
            assertTrue(who.startsWith("@android:requestPermissions:"));
            assertEquals(0, code);
            assertArrayEquals(new String[]{WRITE},
                    intent.getStringArrayExtra("android.content.pm.extra.REQUEST_PERMISSIONS_NAMES"));
            requests++;
            if (fail) throw new IllegalStateException("simulated launch failure");
        }
        CameraPermission fragment() {
            return (CameraPermission)getFragmentManager().findFragmentByTag("CameraPermission");
        }
        void start() {
            CameraPermission.start(this, 0, WRITE, "Save your photos?", CameraPermissionTest::record);
        }
    }

    public static void record(int code, boolean accepted) {
        assertEquals(0, code);
        responses++;
        last = accepted;
    }
    static void drain() { Shadows.shadowOf(Looper.getMainLooper()).idle(); }
    static void reset() { requests = responses = 0; granted = last = fail = false; }

    @Test public void permissionFlow() {
        for (int target : new int[]{27, 28}) {
            RuntimeEnvironment.getApplication().getApplicationInfo().targetSdkVersion = target;
            for (boolean rationale : new boolean[]{false, true}) {
                explain = rationale;
                var controller = Robolectric.buildActivity(Host.class).setup();
                Host host = controller.get();
                host.getApplicationInfo().targetSdkVersion = target;
                for (int outcome : new int[]{0, -1, -2, -3, -4}) {
                    reset();
                    fail = outcome == -4;
                    host.start();
                    host.start();
                    drain();
                    if (explain) {
                        assertEquals(0, requests);
                        AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
                        assertTrue(dialog.isShowing());
                        dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                        drain();
                    }
                    assertEquals(1, requests);
                    if (!fail) {
                        CameraPermission fragment = host.fragment();
                        controller.pause().stop().restart().start().resume();
                        host.start();
                        drain();
                        assertEquals(1, requests);
                        fragment.onRequestPermissionsResult(42, new String[]{WRITE}, new int[]{0});
                        assertEquals(0, responses);
                        fragment.onRequestPermissionsResult(0, new String[]{WRITE},
                                outcome == -2 ? new int[0] : outcome == -3 ? null : new int[]{outcome});
                        fragment.onRequestPermissionsResult(0, new String[]{WRITE}, new int[]{0});
                        drain();
                    }
                    assertEquals(1, responses);
                    assertEquals(outcome == 0, last);
                    assertNull(host.fragment());
                }
                if (explain) for (boolean back : new boolean[]{false, true}) {
                    reset();
                    host.start();
                    drain();
                    AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
                    if (back) dialog.cancel();
                    else dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
                    drain();
                    assertEquals(0, requests);
                    assertEquals(1, responses);
                    assertFalse(last);
                    assertNull(host.fragment());
                }
                reset();
                granted = true;
                host.start();
                drain();
                assertEquals(0, requests);
                assertEquals(1, responses);
                assertTrue(last);
                assertNull(host.fragment());
                controller.pause().stop().destroy();
            }
        }
    }

    @Test public void recreation() {
        reset();
        explain = false;
        var controller = Robolectric.buildActivity(Host.class).setup();
        Host host = controller.get();
        host.start();
        drain();
        assertEquals(1, requests);
        controller.recreate();
        drain();
        Host restored = controller.get();
        assertNotSame(host, restored);
        assertEquals(1, requests);
        restored.fragment().onRequestPermissionsResult(0, new String[]{WRITE}, new int[]{0});
        drain();
        assertTrue(last);
        assertEquals(1, responses);
        assertNull(restored.fragment());
        // A fresh process cannot deliver to the previous world's callback.
        restored.getFragmentManager().beginTransaction()
                .add(new CameraPermission(), "CameraPermission").commit();
        drain();
        assertNull(restored.fragment());
        assertEquals(1, requests);
        assertEquals(1, responses);
        controller.pause().stop().destroy();
    }

    @Test public void rationaleRecreationAndStaleHost() {
        reset();
        explain = true;
        var controller = Robolectric.buildActivity(Host.class).setup();
        Host old = controller.get();
        old.start();
        drain();
        AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
        controller.recreate();
        drain();
        assertFalse(dialog.isShowing());
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
        drain();
        assertEquals(0, requests);
        assertEquals(0, responses);
        Host host = controller.get();
        AlertDialog current = ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(current.isShowing());
        current.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
        drain();
        assertEquals(1, requests);
        host.fragment().onRequestPermissionsResult(0, new String[]{WRITE}, new int[]{-1});
        drain();
        assertEquals(1, responses);
        assertFalse(last);
        controller.pause().stop().destroy();
        host.start();
        drain();
        assertEquals(1, requests);
        assertEquals(2, responses);
        assertFalse(last);
    }
}
