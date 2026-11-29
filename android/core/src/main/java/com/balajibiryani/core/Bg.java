package com.balajibiryani.core;

import android.os.Handler;
import android.os.Looper;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadFactory;

/** Tiny background runner. Deliberately avoids java.util.function for old devices. */
public final class Bg {
    public interface Work<T> { T run() throws AppError; }
    public interface Callback<T> { void on(T value); }
    public interface Failure { void on(AppError error); }

    private static final ExecutorService POOL = Executors.newCachedThreadPool(new ThreadFactory() {
        private int n = 1;
        @Override public synchronized Thread newThread(Runnable r) {
            Thread t = new Thread(r, "balajibiryani-bg-" + (n++));
            t.setPriority(Thread.NORM_PRIORITY - 1);
            return t;
        }
    });
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private Bg() {}

    public static <T> void run(Work<T> work, Callback<T> ok, Failure fail) {
        POOL.execute(() -> {
            try {
                T value = work.run();
                MAIN.post(() -> { if (ok != null) ok.on(value); });
            } catch (AppError e) {
                MAIN.post(() -> { if (fail != null) fail.on(e); });
            } catch (Throwable t) {
                MAIN.post(() -> { if (fail != null) fail.on(AppError.from(t)); });
            }
        });
    }

    public static void main(Runnable r) {
        if (Looper.myLooper() == Looper.getMainLooper()) r.run();
        else MAIN.post(r);
    }
}
