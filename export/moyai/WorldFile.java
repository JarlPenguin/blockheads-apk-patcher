package moyai;

import java.io.EOFException;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.Charset;
import java.util.Arrays;

/**
 * Reads just enough of a world's data.mdb: an LMDB file as 32-bit programs write it.
 *
 * LMDB never writes over the pages of the last saved state: it writes the new ones elsewhere and
 * then one of the two "meta" pages at the start, which points to them. So a copy is good when
 * that page is the same before and after copying.
 */
final class WorldFile {
    private static final int MAGIC = 0xBEEFC0DE, BIG_VALUE = 1, SUB_DATABASE = 2, BRANCH = 1, HEAD = 12;
    private static final Charset UTF8 = Charset.forName("UTF-8");

    private final RandomAccessFile file;
    private int root, pageSize = 4096;
    private long state = -1, pages;

    private WorldFile(RandomAccessFile file) throws IOException {
        this.file = file;
        for (int i = 0; i < 2; i++) {
            ByteBuffer b = read(i * 4096L, 92);
            if (b.getInt(HEAD) != MAGIC) throw new IOException("not a world");
            long txn = b.getInt(88) & 0xffffffffL;
            if (txn > state) {
                state = txn;
                root = b.getInt(80);
                pages = (b.getInt(84) & 0xffffffffL) + 1;
                pageSize = b.getInt(28);
            }
        }
        if (pageSize != 4096) throw new IOException("unexpected page size " + pageSize);
        if (file.length() < pages * pageSize) throw new EOFException("the file is cut short");
    }

    /** The world's name, or null when the file holds no world (an online one keeps nearly nothing here). */
    static String name(File f) throws IOException {
        try (RandomAccessFile r = new RandomAccessFile(f, "r")) {
            return new WorldFile(r).name();
        }
    }

    /** Copies the file as it was last saved, also while the game has it open. */
    static void copy(File from, File to) throws IOException {
        byte[] buffer = new byte[1 << 16];
        for (int i = 0; i < 20; i++) {
            try (RandomAccessFile r = new RandomAccessFile(from, "r"); OutputStream out = new FileOutputStream(to)) {
                long before = new WorldFile(r).state;
                r.seek(0);
                for (int n; (n = r.read(buffer)) > 0; ) out.write(buffer, 0, n);
                if (new WorldFile(r).state == before && name(to) != null) return;
            }
        }
        throw new IOException("the game kept saving the world");
    }

    private String name() throws IOException {
        byte[] main = find(root, "main", 0);
        if (main == null) return null;
        byte[] world = find(ByteBuffer.wrap(main).order(ByteOrder.LITTLE_ENDIAN).getInt(24), "worldv2", 0);
        if (world == null) return null;
        String text = new String(world, UTF8);
        int at = text.indexOf("<key>worldName</key>"), from = at < 0 ? -1 : text.indexOf("<string>", at);
        if (from < 0) return null;
        return text.substring(from + 8, text.indexOf("</string>", from))
                .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&apos;", "'").replace("&amp;", "&");
    }

    /** The value of a key in the tree that starts at a page. Looks at every page: these trees are tiny. */
    private byte[] find(int page, String key, int depth) throws IOException {
        if (page == -1) return null;
        if (depth > 20) throw new IOException("damaged world");
        ByteBuffer b = read((page & 0xffffffffL) * pageSize, pageSize);
        boolean branch = (b.getShort(6) & BRANCH) != 0;
        int count = ((b.getShort(8) & 0xffff) - HEAD) / 2;
        for (int i = 0; i < count; i++) {
            int at = b.getShort(HEAD + 2 * i) & 0xffff;
            int low = b.getInt(at), flags = b.getShort(at + 4), keySize = b.getShort(at + 6) & 0xffff;
            if (branch) {
                byte[] found = find(low, key, depth + 1);
                if (found != null) return found;
            } else if (key.equals(new String(b.array(), at + 8, keySize, UTF8))) {
                int from = at + 8 + keySize;
                if ((flags & BIG_VALUE) != 0) return read((b.getInt(from) & 0xffffffffL) * pageSize + HEAD, low).array();
                return Arrays.copyOfRange(b.array(), from, from + ((flags & SUB_DATABASE) != 0 ? 28 : low));
            }
        }
        return null;
    }

    private ByteBuffer read(long at, int size) throws IOException {
        if (size < 0 || at + size > file.length()) throw new EOFException("damaged world");
        byte[] b = new byte[size];
        file.seek(at);
        file.readFully(b);
        return ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN);
    }
}
