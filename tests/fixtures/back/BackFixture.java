package fixture;

import android.app.Activity;
import android.util.Log;

/** Test the appended helper DEX and the shared loader, including early Back. */
public final class BackFixture {
    private static native boolean ready();

    public static void press(Activity activity) {
        try {
            if (!ready()) Log.e("BackFixture", "Native initialization incomplete");
        } catch (UnsatisfiedLinkError e) {
            Log.w("BackFixture", "Native probe unavailable", e);
        }
        activity.moveTaskToBack(true);
    }
}
