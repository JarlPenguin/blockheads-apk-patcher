public class StorageTest {
    static final String WRITE = "android.permission.WRITE_EXTERNAL_STORAGE";
    static Storage current;
    static int SDK_INT, checks, requests;
    static boolean focus, finishing, destroyed, granted, hidden, replaceOnHide;

    public static Storage getActivity() { return current; }
    public StorageTest primaryContainer() { return this; }
    public static void hide(StorageTest view) {
        assert view == current;
        hidden = true;
        if (replaceOnHide) current = new Storage();
    }
    public static boolean access$000() { return focus; }
    public boolean isFinishing() { return finishing; }
    public boolean isDestroyed() {
        assert SDK_INT >= 17;
        return destroyed;
    }
    public static int checkSelfPermission(StorageTest context, String permission) {
        assert hidden && focus && context == current && WRITE.equals(permission);
        checks++;
        return granted ? 0 : -1;
    }
    public static void requestPermissions(StorageTest activity, String[] permissions, int code) {
        assert activity == current && code == 0x7f8d1e5;
        assert permissions.length == 1 && WRITE.equals(permissions[0]);
        requests++;
        assert requests == 1;
        current.run(); // re-enter before the system delivers a result
    }

    public static void main(String[] args) throws Exception {
        Storage runnable = new Storage();
        java.lang.reflect.Field paused = Storage.class.getDeclaredField("mPaused");
        paused.setAccessible(true);
        for (int sdk : new int[]{12, 22, 23, 25, 28, 30, 35}) {
            SDK_INT = sdk;
            for (boolean alreadyGranted : new boolean[]{true, false}) {
                current = null;
                checks = requests = 0;
                granted = alreadyGranted;
                runnable.run();
                current = new Storage();
                focus = false;
                runnable.run();
                focus = true;
                finishing = true;
                runnable.run();
                finishing = false;
                destroyed = true;
                runnable.run();
                destroyed = false;
                paused.setBoolean(current, true);
                runnable.run();
                paused.setBoolean(current, false);
                replaceOnHide = true;
                runnable.run();
                replaceOnHide = false;
                assert checks == 0 && requests == 0;
                hidden = false;
                runnable.run();
                assert hidden;
                granted = !alreadyGranted;
                runnable.run();
                assert checks == (sdk >= 23 ? 1 : 0);
                assert requests == (sdk >= 23 && !alreadyGranted ? 1 : 0);
            }
        }
    }
}
