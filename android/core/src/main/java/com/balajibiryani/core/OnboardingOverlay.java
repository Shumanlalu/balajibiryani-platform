package com.balajibiryani.core;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * Four to six short steps that highlight only essential controls. Shown once per account,
 * replayable from Help/Settings. Completion is also reported to /auth/onboarding/complete.
 */
public final class OnboardingOverlay {
    private OnboardingOverlay() {}

    public static void show(Activity activity, String[] steps, View[] targets, boolean force, Runnable after) {
        if (activity == null || activity.isFinishing()) return;
        SessionStore session = new SessionStore(activity);
        if (!force && (session.isOnboardingDone() || session.guideSeenHere())) {
            if (after != null) after.run();
            return;
        }
        final String[] copy = steps == null || steps.length == 0
                ? new String[]{"Welcome to Balaji Biryani", "Browse restaurants", "Build your cart", "Track your order"}
                : steps;
        FrameLayout overlay = new FrameLayout(activity);
        overlay.setClickable(true);
        overlay.setBackgroundColor(Color.TRANSPARENT);
        Shade shade = new Shade(activity);
        FrameLayout.LayoutParams shadeLp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT);
        overlay.addView(shade, shadeLp);

        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundResource(R.drawable.bg_card);
        card.setElevation(12f);
        TextView heading = Ui.text(activity, "", 17, true,
                activity.getResources().getColor(R.color.bb_orange_dark));
        TextView body = Ui.text(activity, "", 14, false,
                activity.getResources().getColor(R.color.bb_ink));
        body.setPadding(0, Ui.dp(activity, 6), 0, Ui.dp(activity, 6));
        LinearLayout buttons = new LinearLayout(activity);
        buttons.setOrientation(LinearLayout.HORIZONTAL);
        buttons.setGravity(Gravity.END);
        Button skip = Ui.button(activity, activity.getString(R.string.core_skip), false);
        Button next = Ui.button(activity, activity.getString(R.string.core_next), true);
        buttons.addView(skip);
        buttons.addView(next);
        card.addView(heading);
        card.addView(body);
        card.addView(buttons);
        overlay.addView(card, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));

        ViewGroup decor = (ViewGroup) activity.getWindow().getDecorView();
        decor.addView(overlay, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));

        final int[] index = {0};
        Runnable draw = () -> {
            String step = copy[index[0]];
            String[] parts = step.split("\\|", 2);
            heading.setText(parts[0]);
            body.setText(parts.length > 1 ? parts[1] : "Tap here when you are ready.");
            next.setText(index[0] == copy.length - 1 ? activity.getString(R.string.core_done)
                    : activity.getString(R.string.core_next));
            shade.hole(null);
            View target = targets != null && index[0] < targets.length ? targets[index[0]] : null;
            Rect rect = screenRect(target);
            if (rect != null) {
                int pad = Ui.dp(activity, 6);
                rect.inset(-pad, -pad);
                shade.hole(rect);
            }
            positionCard(card, rect, activity);
            shade.invalidate();
        };

        Runnable finish = () -> {
            decor.removeView(overlay);
            session.markGuideSeenHere();
            session.setOnboardingDone(true);
            Bg.run(() -> {
                ApiClient.get(activity).post("/auth/onboarding/complete", new JSONObject());
                return true;
            }, null, e -> { /* guide is local too; never block the user */ });
            if (after != null) after.run();
        };
        final Runnable done = finish;
        next.setOnClickListener(v -> {
            if (index[0] < copy.length - 1) {
                index[0]++;
                draw.run();
            } else done.run();
        });
        skip.setOnClickListener(v -> done.run());

        overlay.post(draw);
    }

    private static Rect screenRect(View view) {
        if (view == null || view.getVisibility() != View.VISIBLE) return null;
        int[] loc = new int[2];
        view.getLocationOnScreen(loc);
        if (loc[1] <= 0 && view.getHeight() == 0) return null;
        return new Rect(loc[0], loc[1], loc[0] + view.getWidth(), loc[1] + view.getHeight());
    }

    private static void positionCard(LinearLayout card, Rect hole, Activity activity) {
        int width = Math.min(Ui.dp(activity, 340), activity.getResources().getDisplayMetrics().widthPixels
                - Ui.dp(activity, 32));
        card.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.AT_MOST),
                View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        int h = card.getMeasuredHeight();
        int screenW = activity.getResources().getDisplayMetrics().widthPixels;
        int screenH = activity.getResources().getDisplayMetrics().heightPixels;
        int x = Math.max(Ui.dp(activity, 16), (screenW - width) / 2);
        int y = screenH / 2 - h / 2;
        if (hole != null) {
            x = Math.max(Ui.dp(activity, 12), Math.min(hole.left, screenW - width - Ui.dp(activity, 12)));
            y = hole.bottom + Ui.dp(activity, 12);
            if (y + h > screenH - Ui.dp(activity, 16)) y = hole.top - h - Ui.dp(activity, 12);
        }
        y = Math.max(Ui.dp(activity, 12), Math.min(y, screenH - h - Ui.dp(activity, 12)));
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(width, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = x;
        lp.topMargin = y;
        card.setLayoutParams(lp);
    }

    private static final class Shade extends View {
        private Rect hole;
        private final Paint dim = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);

        Shade(Activity activity) {
            super(activity);
            dim.setColor(0x99000000);
            line.setColor(activity.getResources().getColor(R.color.bb_orange));
            line.setStyle(Paint.Style.STROKE);
            line.setStrokeWidth(Ui.dp(activity, 2));
        }

        void hole(Rect r) { this.hole = r; }

        @Override protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            int w = getWidth();
            int h = getHeight();
            if (hole == null) {
                canvas.drawRect(0, 0, w, h, dim);
                return;
            }
            canvas.drawRect(0, 0, w, Math.max(0, hole.top), dim);
            canvas.drawRect(0, hole.bottom, w, h, dim);
            canvas.drawRect(0, hole.top, Math.max(0, hole.left), hole.bottom, dim);
            canvas.drawRect(hole.right, hole.top, w, hole.bottom, dim);
            canvas.drawRect(hole, line);
        }
    }
}
