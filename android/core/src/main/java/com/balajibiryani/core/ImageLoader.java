package com.balajibiryani.core;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.ColorDrawable;
import android.util.LruCache;
import android.widget.ImageView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

/** Dependency-free image cache: small LRU memory cache plus files in the app cache dir. */
public final class ImageLoader {
    private static final int MAX_MEMORY_BYTES = 4 * 1024 * 1024;
    private static ImageLoader instance;

    private final Context context;
    private final File diskDir;
    private final LruCache<String, Bitmap> memory = new LruCache<String, Bitmap>(MAX_MEMORY_BYTES) {
        @Override protected int sizeOf(String key, Bitmap value) { return value.getByteCount(); }
    };

    private ImageLoader(Context context) {
        this.context = context.getApplicationContext();
        diskDir = new File(this.context.getCacheDir(), "balajibiryani-img");
        if (!diskDir.exists()) diskDir.mkdirs();
    }

    public static synchronized ImageLoader get(Context context) {
        if (instance == null) instance = new ImageLoader(context);
        return instance;
    }

    public void load(ImageView view, String url) {
        if (view == null) return;
        if (url == null || url.trim().isEmpty()) {
            view.setImageDrawable(new ColorDrawable(context.getResources().getColor(R.color.bb_line)));
            return;
        }
        String resolvedUrl = url;
        if (!resolvedUrl.startsWith("http://") && !resolvedUrl.startsWith("https://")) {
            String base = ApiClient.resolveBaseUrl(context);
            int marker = base.indexOf("/api/");
            if (marker > 0) base = base.substring(0, marker);
            resolvedUrl = base + (resolvedUrl.startsWith("/") ? "" : "/") + resolvedUrl;
        }
        final String imageUrl = resolvedUrl;
        view.setTag(imageUrl);
        Bitmap cached = memory.get(imageUrl);
        if (cached != null) {
            view.setImageBitmap(cached);
            return;
        }
        view.setImageDrawable(new ColorDrawable(context.getResources().getColor(R.color.bb_line)));
        Bg.run(() -> {
                    Bitmap bitmap = fromDisk(imageUrl);
                    if (bitmap == null) {
                        bitmap = download(imageUrl);
                        if (bitmap != null) toDisk(imageUrl, bitmap);
                    }
                    if (bitmap != null) memory.put(imageUrl, bitmap);
                    return bitmap;
                },
                bitmap -> {
                    if (bitmap != null && imageUrl.equals(view.getTag())) view.setImageBitmap(bitmap);
                },
                error -> { /* placeholder remains */ });
    }

    private Bitmap fromDisk(String url) {
        try {
            File f = new File(diskDir, key(url));
            if (!f.exists()) return null;
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inPreferredConfig = Bitmap.Config.RGB_565;
            return BitmapFactory.decodeFile(f.getAbsolutePath(), o);
        } catch (Exception e) {
            return null;
        }
    }

    private void toDisk(String url, Bitmap bitmap) {
        try {
            File f = new File(diskDir, key(url));
            FileOutputStream out = new FileOutputStream(f);
            bitmap.compress(Bitmap.CompressFormat.JPEG, 75, out);
            out.close();
        } catch (Exception ignored) {}
    }

    private Bitmap download(String url) throws AppError {
        if (!url.startsWith("http://") && !url.startsWith("https://")) return null;
        HttpURLConnection conn;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
        } catch (Exception e) {
            throw AppError.from(e);
        }
        try {
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(15000);
            conn.setInstanceFollowRedirects(true);
            int status = conn.getResponseCode();
            if (status < 200 || status >= 300) return null;
            InputStream in = conn.getInputStream();
            try {
                BitmapFactory.Options bounds = new BitmapFactory.Options();
                bounds.inJustDecodeBounds = true;
                byte[] bytes = readAll(in);
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);
                int sample = 1;
                int max = 900;
                while (bounds.outWidth / sample > max || bounds.outHeight / sample > max) sample *= 2;
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inSampleSize = sample;
                options.inPreferredConfig = Bitmap.Config.RGB_565;
                return BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
            } finally {
                in.close();
            }
        } catch (Exception e) {
            throw AppError.from(e);
        } finally {
            conn.disconnect();
        }
    }

    private static byte[] readAll(InputStream in) throws Exception {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static String key(String url) {
        try {
            byte[] hash = MessageDigest.getInstance("MD5").digest(url.getBytes("UTF-8"));
            StringBuilder b = new StringBuilder();
            for (byte x : hash) b.append(String.format("%02x", x));
            return b + ".jpg";
        } catch (Exception e) {
            return Integer.toHexString(url.hashCode()) + ".jpg";
        }
    }
}
