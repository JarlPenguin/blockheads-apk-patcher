package moyai;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

/** Runs while a photo is being chosen in the middle of an online game: since Android 15 an app nobody sees is left without network after five seconds. */
public final class Stay extends Service {
    /** The game opens another app and waits for what is chosen there. It is still on the screen, so it may start this. */
    public static void leaving(Activity a, Intent to) {
        try {
            if (Intent.ACTION_PICK.equals(to.getAction()) && Screen.online()) a.startService(new Intent(a, Stay.class));
        } catch (RuntimeException | UnsatisfiedLinkError e) { // the photo can be chosen all the same
            Log.e("moyai", "stay", e);
        }
    }

    public static void back(Activity a) { a.stopService(new Intent(a, Stay.class)); }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        Notification.Builder n;
        if (Build.VERSION.SDK_INT >= 26) {
            ((NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE)).createNotificationChannel(new NotificationChannel("stay", "Online game", NotificationManager.IMPORTANCE_LOW));
            n = new Notification.Builder(this, "stay");
        } else n = new Notification.Builder(this);
        startForeground(1, n.setSmallIcon(android.R.drawable.ic_menu_gallery).setContentTitle("Still connected to the world").setContentText("Choose a photo to go back to the game").build());
        new Handler(Looper.getMainLooper()).postDelayed(this::stopSelf, 5 * 60_000); // forgotten: not on the battery's account
        return START_NOT_STICKY;
    }

    @Override public void onTaskRemoved(Intent i) { stopSelf(); }
    @Override public IBinder onBind(Intent i) { return null; }
}
