package moyai;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.util.Log;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * "Export world": saves a world as a .zip wherever the player says. Opened from a world's options in
 * the game (patches/exportworld.c), or from the menu of the game's icon, where it asks which world.
 * Android's own file picker does the asking, so it needs no permission.
 */
public class ExportActivity extends Activity {
    private File world;  // the folder of the chosen one

    /** Called by patches/exportworld.c. */
    static void open(Activity game, String id) {
        game.startActivity(new Intent(game, ExportActivity.class).putExtra("world", id));
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (state != null) {  // Android closed us behind the file picker
            String path = state.getString("world");
            world = path == null ? null : new File(path);
            if (world != null) return;
        }
        String asked = getIntent().getStringExtra("world");
        final List<File> folders = new ArrayList<>();
        final List<String> names = new ArrayList<>();
        File[] all = new File(getFilesDir(), "Library/Application Support/saves").listFiles();
        for (File f : all == null ? new File[0] : all) {
            if (asked != null && !asked.equals(f.getName())) continue;
            try {
                String name = WorldFile.name(new File(f, "world_db/data.mdb"));
                if (name == null) continue;
                folders.add(f);
                names.add(name);
            } catch (IOException e) {
                Log.w("WorldExport", f + ": " + e);
            }
        }
        if (names.isEmpty()) {
            say(asked != null ? "This world has not been saved yet. Play it once and try again."
                    : "There are no worlds on this device yet. Online worlds are kept by their server.");
            return;
        }
        if (asked != null) {
            choosePlace(folders.get(0), names.get(0));
            return;
        }
        new AlertDialog.Builder(this).setTitle("Export which world?")
                .setItems(names.toArray(new String[0]), (dialog, i) -> choosePlace(folders.get(i), names.get(i)))
                .setOnCancelListener(dialog -> finish()).show();
    }

    private void choosePlace(File folder, String name) {
        world = folder;
        String file = name.replaceAll("[^\\p{L}\\p{N} _-]", "").trim();
        try {
            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/zip").putExtra(Intent.EXTRA_TITLE, (file.isEmpty() ? "world" : file) + ".zip"), 1);
        } catch (android.content.ActivityNotFoundException e) {
            say("This device has no app to choose where to save files.");
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (world != null) state.putString("world", world.getPath());
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (result != RESULT_OK || data == null || data.getData() == null || world == null) {
            finish();
            return;
        }
        final Uri to = data.getData();
        final File from = world;
        world = null;  // if Android restarts us from here on, begin with the list again
        final ProgressDialog wait = ProgressDialog.show(this, null, "Exporting…", true, false);
        new Thread(() -> {
            String message;
            try {
                export(from, to);
                message = "World exported.";
            } catch (Exception e) {
                Log.e("WorldExport", "failed", e);
                message = "The world could not be exported: " + e.getMessage();
                try {  // a cut .zip must not pass for a good one
                    DocumentsContract.deleteDocument(getContentResolver(), to);
                } catch (Exception ignored) {
                }
            }
            final String text = message;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                wait.dismiss();
                say(text);
            });
        }).start();
    }

    private void export(File world, Uri to) throws IOException {
        File copy = File.createTempFile("world", ".mdb", getCacheDir());
        try {
            WorldFile.copy(new File(world, "world_db/data.mdb"), copy);
            OutputStream out = getContentResolver().openOutputStream(to, "wt");
            if (out == null) throw new IOException("the chosen place can't be written");
            try (ZipOutputStream zip = new ZipOutputStream(out)) {
                String folder = world.getName() + "/";
                add(zip, folder + "world_db/data.mdb", copy);
                addAll(zip, folder + "map/", new File(world, "map"));
            }
        } finally {
            copy.delete();
        }
    }

    private static void addAll(ZipOutputStream zip, String folder, File from) throws IOException {
        File[] files = from.listFiles();
        for (File f : files == null ? new File[0] : files) {
            if (f.isDirectory()) addAll(zip, folder + f.getName() + "/", f);
            else add(zip, folder + f.getName(), f);
        }
    }

    private static void add(ZipOutputStream zip, String name, File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            zip.putNextEntry(new ZipEntry(name));
            byte[] b = new byte[1 << 16];
            for (int n; (n = in.read(b)) > 0; ) zip.write(b, 0, n);
            zip.closeEntry();
        } catch (FileNotFoundException e) {
            if (name.endsWith(".mdb")) throw e;  // a picture of the map the game has just replaced: it draws it again
        }
    }

    private void say(String text) {
        new AlertDialog.Builder(this).setMessage(text).setPositiveButton(android.R.string.ok, null)
                .setOnDismissListener(dialog -> finish()).show();
    }
}
