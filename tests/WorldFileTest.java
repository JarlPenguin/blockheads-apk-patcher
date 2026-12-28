package moyai;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.util.Arrays;

/** Run by tests/run.py. Makes a tiny world file by hand and reads it back. */
class WorldFileTest {
    static final int PAGE = 4096;

    static ByteBuffer page(byte[] file, int n, int flags) {
        ByteBuffer b = ByteBuffer.wrap(file, n * PAGE, PAGE).slice().order(ByteOrder.LITTLE_ENDIAN);
        b.putInt(0, n).putShort(6, (short) flags);
        return b;
    }

    static void node(ByteBuffer b, int flags, String key, byte[] value, int size) {
        int at = PAGE - 8 - key.length() - value.length;
        b.putShort(8, (short) 14).putShort(12, (short) at);  // one node
        b.putInt(at, size).putShort(at + 4, (short) flags).putShort(at + 6, (short) key.length());
        b.position(at + 8);
        b.put(key.getBytes()).put(value);
    }

    static byte[] world(String plist, int txn) {
        byte[] file = new byte[6 * PAGE], text = plist.getBytes();
        for (int i = 0; i < 2; i++) {
            ByteBuffer m = page(file, i, 8);
            m.putInt(12, 0xBEEFC0DE).putInt(28, PAGE).putInt(80, i == txn % 2 ? 2 : -1).putInt(84, 5).putInt(88, i == txn % 2 ? txn : txn - 1);
        }
        byte[] sub = new byte[28];
        ByteBuffer.wrap(sub).order(ByteOrder.LITTLE_ENDIAN).putInt(24, 3);
        node(page(file, 2, 2), 2, "main", sub, 28);
        node(page(file, 3, 2), 1, "worldv2", new byte[]{4, 0, 0, 0}, text.length);  // the value is in page 4
        page(file, 4, 4);
        System.arraycopy(text, 0, file, 4 * PAGE + 12, text.length);
        return file;
    }

    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
        System.out.println("ok: " + what);
    }

    static boolean fails(File f, File to) {
        try {
            WorldFile.copy(f, to);
            return false;
        } catch (IOException e) {
            return true;
        }
    }

    public static void main(String[] args) throws Exception {
        File f = File.createTempFile("world", ".mdb"), to = File.createTempFile("copy", ".mdb");
        byte[] good = world("<dict><key>worldName</key>\n<string>Tom &amp; &lt;b&gt;</string></dict>", 7);
        Files.write(f.toPath(), good);
        check("Tom & <b>".equals(WorldFile.name(f)), "reads the name from the newest saved state");
        WorldFile.copy(f, to);
        check(Arrays.equals(good, Files.readAllBytes(to.toPath())), "copies the file");
        Files.write(f.toPath(), world("<dict></dict>", 7));
        check(WorldFile.name(f) == null, "a file without a world is left out");
        Files.write(f.toPath(), Arrays.copyOf(good, 5 * PAGE));
        check(fails(f, to), "refuses a file that is cut short");
        Files.write(f.toPath(), new byte[2 * PAGE]);
        check(fails(f, to), "refuses a file that is not a world");

        Files.write(f.toPath(), Arrays.copyOf(good, 64 << 20));
        final boolean[] stop = {false};
        Thread game = new Thread(() -> {
            try (RandomAccessFile r = new RandomAccessFile(f, "rw")) {
                for (int txn = 9; !stop[0]; txn += 2) {
                    r.seek(PAGE + 88);
                    r.write(ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN).putInt(txn).array());
                    synchronized (stop) { }
                }
            } catch (IOException e) {
                throw new RuntimeException(e);
            }
        });
        game.start();
        Thread.sleep(50);
        boolean refused = fails(f, to);
        synchronized (stop) { stop[0] = true; }
        game.join();
        check(refused, "never accepts a copy made while the game was saving");
        f.delete();
        to.delete();
    }
}
