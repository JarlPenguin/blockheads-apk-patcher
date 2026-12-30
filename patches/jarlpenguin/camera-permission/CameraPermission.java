package patches.camera;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Fragment;
import android.app.FragmentManager;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.util.Log;
import java.lang.ref.WeakReference;

/** New 1.7.6 camera repair. Entered only for missing runtime permission (API 23+). */
public final class CameraPermission extends Fragment {
    public interface Result {
        void complete(int code, boolean granted);
    }

    private static final String TAG = "CameraPermission";
    // A second tap can arrive before the asynchronous add is visible by tag.
    private static WeakReference<Activity> pending = new WeakReference<>(null);
    private Result result;
    private int code;
    private String permission, rationale;
    private boolean requested;
    private AlertDialog dialog;

    public static void start(Activity host, int code, String permission, String rationale, Result result) {
        host.runOnUiThread(() -> {
            if (host.isFinishing() || host.isDestroyed() || host.isChangingConfigurations()) {
                result.complete(code, false);
                return;
            }
            FragmentManager manager = host.getFragmentManager();
            if (pending.get() == host || manager.findFragmentByTag(TAG) != null) return;
            CameraPermission fragment = new CameraPermission();
            fragment.code = code;
            fragment.permission = permission;
            fragment.rationale = rationale;
            fragment.result = result;
            try {
                manager.beginTransaction().add(fragment, TAG).commit();
                pending = new WeakReference<>(host);
            } catch (IllegalStateException e) {
                Log.w(TAG, "Cannot add permission request", e);
                result.complete(code, false);
            }
        });
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (pending.get() == getActivity()) pending.clear();
        // Keep the one in-flight request across rotation. After process death
        // the game and its native callback are gone; discard the restored shell.
        setRetainInstance(true);
    }

    @Override public void onResume() {
        super.onResume();
        Activity host = getActivity();
        if (result == null || host.isFinishing() || host.isDestroyed()) {
            finish(false);
        } else if (host.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED) {
            finish(true);
        } else if (!requested && dialog == null) {
            if (rationale != null && host.shouldShowRequestPermissionRationale(permission)) {
                dialog = new AlertDialog.Builder(host, android.R.style.Theme_Material_Dialog_Alert)
                        .setMessage(rationale)
                        .setPositiveButton("OK", (d, which) -> { if (d == dialog) request(); })
                        .setNegativeButton("Cancel", (d, which) -> { if (d == dialog) finish(false); })
                        .setOnCancelListener(d -> { if (d == dialog) finish(false); })
                        .show();
            } else {
                request();
            }
        }
    }

    private void request() {
        if (requested || result == null) return;
        dialog = null;
        Activity host = getActivity();
        if (!isResumed() || host == null || host.isFinishing() || host.isDestroyed()) {
            finish(false);
            return;
        }
        requested = true;
        try {
            requestPermissions(new String[]{permission}, code);
        } catch (RuntimeException e) {
            Log.w(TAG, "Cannot request storage permission", e);
            finish(false);
        }
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] grants) {
        if (!requested || request != code || result == null) return;
        finish(permissions != null && permissions.length == 1 && permission.equals(permissions[0])
                && grants != null && grants.length == 1 && grants[0] == PackageManager.PERMISSION_GRANTED);
    }

    private void finish(boolean granted) {
        Result callback = result;
        result = null;
        FragmentManager manager = getFragmentManager();
        if (manager != null && !manager.isDestroyed() && !isRemoving()) {
            manager.beginTransaction().remove(this).commitAllowingStateLoss();
        }
        if (callback != null) callback.complete(code, granted);
    }

    @Override public void onStop() {
        if (dialog != null) {
            dialog.dismiss();
            dialog = null;
        }
        super.onStop();
    }
}
