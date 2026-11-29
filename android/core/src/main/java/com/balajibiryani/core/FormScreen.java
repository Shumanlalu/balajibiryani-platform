package com.balajibiryani.core;

import android.Manifest;
import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;

import androidx.core.content.FileProvider;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/** Generic form rendered from Field descriptors and submitted to a backend endpoint. */
public class FormScreen extends ApiActivity {
    private static final int PICK_IMAGE = 71;
    private static final int TAKE_PHOTO = 72;
    private static final int CAMERA_PERMISSION = 73;
    private static final int MAX_IMAGE_SIDE = 1200;
    private static final int MAX_IMAGE_BYTES = 2 * 1024 * 1024;

    private final ArrayList<View> controls = new ArrayList<>();
    private final ArrayList<Field> fields = new ArrayList<>();
    private final Map<String, String> imageUrls = new HashMap<>();
    private final Map<String, byte[]> pendingImages = new HashMap<>();
    private String imageFieldKey = "";
    private File cameraFile;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String title = extra("title");
        screen(title.isEmpty() ? "Balaji Biryani" : title, extra("subtitle"));
        ArrayList<Field> passed = getIntent().getParcelableArrayListExtra("fields");
        if (passed != null && !passed.isEmpty()) fields.addAll(passed);
        else {
            String preset = extra("fieldsPreset");
            if (!preset.isEmpty()) {
                for (Field f : FormPresets.get(preset)) fields.add(f);
            }
        }
        JSONObject prefill = jsonExtra("item");
        for (Field f : fields) {
            String value = f.value;
            if (prefill.has(f.key) && !prefill.opt(f.key).equals(JSONObject.NULL)) {
                value = String.valueOf(prefill.opt(f.key));
            }
            root.addView(Ui.label(this, f.label + (f.required ? " *" : "")));
            View control = control(f, value);
            root.addView(control);
            controls.add(control);
        }
        Button submit = Ui.button(this, extra("submitLabel").isEmpty() ? "Save" : extra("submitLabel"), true);
        submit.setOnClickListener(v -> submit());
        root.addView(submit);
        if (!extra("note").isEmpty()) {
            TextView note = Ui.text(this, extra("note"), 13, false,
                    getResources().getColor(R.color.bb_muted));
            note.setPadding(0, Ui.dp(this, 10), 0, 0);
            root.addView(note);
        }
    }

    private View control(Field f, String value) {
        if (Field.SELECT.equals(f.type)) {
            Spinner spinner = new Spinner(this);
            String[] labels = f.options.length == 0 ? new String[]{""} : f.options;
            ArrayAdapter<String> adapter = new ArrayAdapter<>(this,
                    android.R.layout.simple_spinner_dropdown_item, labels);
            spinner.setAdapter(adapter);
            String selectedValue = "";
            for (int i = 0; i < f.options.length; i++) {
                String candidate = f.optionValues.length == 0 ? f.options[i] : f.optionValues[i];
                if (candidate.equals(value)) {
                    spinner.setSelection(i);
                    selectedValue = candidate;
                    break;
                }
            }
            spinner.setTag(selectedValue);
            spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
                @Override public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                    int index = Math.min(position, f.optionValues.length - 1);
                    String candidate = f.optionValues.length == 0
                            ? String.valueOf(parent.getItemAtPosition(position))
                            : f.optionValues[index];
                    parent.setTag(candidate == null ? "" : candidate);
                }
                @Override public void onNothingSelected(AdapterView<?> parent) {}
            });
            return spinner;
        }
        if (Field.SWITCH.equals(f.type)) {
            Switch toggle = new Switch(this);
            toggle.setChecked(Json.bool(value));
            toggle.setText("Enabled");
            toggle.setTextColor(getResources().getColor(R.color.bb_ink));
            toggle.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 14));
            return toggle;
        }
        if (Field.IMAGE.equals(f.type)) return imageControl(f, value);
        boolean password = Field.PASSWORD.equals(f.type);
        boolean area = Field.TEXTAREA.equals(f.type);
        EditText e = Ui.edit(this, f.label, value, password, area);
        if (Field.NUMBER.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        } else if (Field.EMAIL.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        } else if (Field.DATE.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_DATETIME | android.text.InputType.TYPE_DATETIME_VARIATION_DATE);
            e.setHint("YYYY-MM-DD");
        }
        return e;
    }

    private View imageControl(Field f, String value) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setTag(f.key);
        ImageView preview = new ImageView(this);
        preview.setAdjustViewBounds(true);
        preview.setMaxHeight(Ui.dp(this, 180));
        preview.setScaleType(ImageView.ScaleType.FIT_START);
        preview.setImageDrawable(new ColorDrawable(getResources().getColor(R.color.bb_line)));
        preview.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        box.addView(preview);

        TextView status = Ui.text(this, "No image selected", 12, false,
                getResources().getColor(R.color.bb_muted));
        status.setTag("status");
        box.addView(status);

        Button gallery = Ui.button(this, "Choose from gallery", false);
        gallery.setOnClickListener(v -> {
            imageFieldKey = f.key;
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
            pick.setType("image/*");
            pick.addCategory(Intent.CATEGORY_OPENABLE);
            try {
                startActivityForResult(Intent.createChooser(pick, "Choose photo"), PICK_IMAGE);
            } catch (Exception e) {
                showFriendlyError(AppError.friendly("No gallery app is available on this device."), null);
            }
        });
        Button camera = Ui.button(this, "Take photo", false);
        camera.setOnClickListener(v -> {
            imageFieldKey = f.key;
            if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_PERMISSION);
            } else {
                takePhoto();
            }
        });
        Button clear = Ui.button(this, "Remove image", false);
        clear.setOnClickListener(v -> {
            imageUrls.remove(f.key);
            pendingImages.remove(f.key);
            preview.setImageDrawable(new ColorDrawable(getResources().getColor(R.color.bb_line)));
            status.setText("No image selected");
        });
        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.addView(gallery);
        actions.addView(camera);
        actions.addView(clear);
        box.addView(actions);

        if (!value.isEmpty()) {
            imageUrls.put(f.key, value);
            status.setText("Image saved on server");
            ImageLoader.get(this).load(preview, absoluteImageUrl(value));
        }
        return box;
    }

    private String absoluteImageUrl(String value) {
        if (value.startsWith("http://") || value.startsWith("https://")) return value;
        String base = ApiClient.resolveBaseUrl(this);
        int marker = base.indexOf("/api/");
        if (marker > 0) base = base.substring(0, marker);
        return base + (value.startsWith("/") ? "" : "/") + value;
    }

    private void takePhoto() {
        try {
            File dir = new File(getCacheDir(), "camera");
            if (!dir.exists()) dir.mkdirs();
            cameraFile = new File(dir, "capture-" + UUID.randomUUID() + ".jpg");
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".balajibiryani.fileprovider", cameraFile);
            Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            intent.putExtra(MediaStore.EXTRA_OUTPUT, uri);
            intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            startActivityForResult(intent, TAKE_PHOTO);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Camera is not available on this device."), null);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == CAMERA_PERMISSION && grantResults.length > 0
                && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            takePhoto();
        } else if (requestCode == CAMERA_PERMISSION) {
            toast("Camera permission is needed to take a photo. You can still choose from the gallery.");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || imageFieldKey.isEmpty()) return;
        if (requestCode == PICK_IMAGE && data != null && data.getData() != null) {
            uploadSelected(imageFieldKey, data.getData());
        } else if (requestCode == TAKE_PHOTO && cameraFile != null && cameraFile.isFile()) {
            uploadSelected(imageFieldKey, Uri.fromFile(cameraFile));
        }
    }

    private void uploadSelected(String key, Uri uri) {
        byte[] bytes;
        try {
            bytes = compressImage(uri);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("That image could not be read. Please try another one."), null);
            return;
        }
        if (bytes.length > MAX_IMAGE_BYTES) {
            showFriendlyError(AppError.friendly("That image is too heavy. Please choose a smaller one."), null);
            return;
        }
        pendingImages.put(key, bytes);
        View box = findImageBox(key);
        uploadImage(key, bytes, box);
    }

    private View findImageBox(String key) {
        for (View view : controls) {
            if (key.equals(view.getTag())) return view;
        }
        return null;
    }

    private void uploadImage(String key, byte[] bytes, View box) {
        runApi(() -> ApiClient.get(this).postImage("/restaurant/mine/uploads/images", bytes,
                        "image/jpeg", "menu-" + UUID.randomUUID() + ".jpg"),
                result -> {
                    JSONObject uploaded = Json.object(result);
                    String url = Json.str(uploaded, "url");
                    if (url.isEmpty()) {
                        showFriendlyError(AppError.friendly("Upload did not return an image path."), null);
                        return;
                    }
                    imageUrls.put(key, url);
                    if (box != null) {
                        // The first child is the preview; the status label is tagged below.
                        ImageView preview = (ImageView) ((LinearLayout) box).getChildAt(0);
                        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                        if (bitmap != null) preview.setImageBitmap(bitmap);
                        TextView status = box.findViewWithTag("status");
                        if (status != null) status.setText("Image uploaded · " + (bytes.length / 1024) + " KB");
                    }
                    toast("Image uploaded.");
                },
                () -> uploadImage(key, bytes, box));
    }

    private byte[] compressImage(Uri uri) throws Exception {
        ContentResolver resolver = getContentResolver();
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        InputStream stream = resolver.openInputStream(uri);
        if (stream == null) throw new Exception("empty image");
        try {
            BitmapFactory.decodeStream(stream, null, bounds);
        } finally {
            stream.close();
        }
        int sample = 1;
        while (bounds.outWidth / sample > MAX_IMAGE_SIDE || bounds.outHeight / sample > MAX_IMAGE_SIDE) {
            sample *= 2;
        }
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inSampleSize = sample;
        options.inPreferredConfig = Bitmap.Config.RGB_565;
        stream = resolver.openInputStream(uri);
        if (stream == null) throw new Exception("empty image");
        Bitmap bitmap;
        try {
            bitmap = BitmapFactory.decodeStream(stream, null, options);
        } finally {
            stream.close();
        }
        if (bitmap == null) throw new Exception("undecodable image");
        int quality = 82;
        ByteArrayOutputStream out;
        while (true) {
            out = new ByteArrayOutputStream();
            bitmap.compress(Bitmap.CompressFormat.JPEG, quality, out);
            if (out.size() <= MAX_IMAGE_BYTES || quality <= 50) break;
            quality -= 12;
        }
        bitmap.recycle();
        return out.toByteArray();
    }

    protected JSONObject body() throws AppError {
        JSONObject body = jsonExtra("extraJson");
        for (int i = 0; i < fields.size(); i++) {
            Field f = fields.get(i);
            View view = controls.get(i);
            String value;
            if (view instanceof EditText) value = ((EditText) view).getText().toString().trim();
            else if (view instanceof Spinner) value = String.valueOf(view.getTag());
            else if (view instanceof Switch) value = ((Switch) view).isChecked() ? "true" : "false";
            else if (Field.IMAGE.equals(f.type)) value = imageUrls.getOrDefault(f.key, "");
            else value = "";
            if (f.required && value.isEmpty()) {
                throw AppError.friendly(f.label + " is required.");
            }
            // Empty optional fields are omitted so PATCH keeps the stored value and
            // the API never receives "" where it expects an integer or null.
            // A cleared id-valued picker is the one explicit exception: it sends
            // null so an item can be moved back to "uncategorised".
            if (value.isEmpty()) {
                if ("PATCH".equalsIgnoreCase(extra("method"))
                        && Field.SELECT.equals(f.type) && f.optionValues.length > 0) {
                    try { body.put(f.key, JSONObject.NULL); } catch (Exception ignored) {}
                }
                continue;
            }
            try {
                if (Field.NUMBER.equals(f.type)) body.put(f.key, Json.integer(value));
                else if (Field.SWITCH.equals(f.type)) body.put(f.key, Json.bool(value));
                else if (Field.SELECT.equals(f.type) && f.optionValues.length > 0 && value.matches("-?\\d+")) {
                    body.put(f.key, Json.integer(value));
                } else body.put(f.key, value);
            } catch (Exception ignored) {}
        }
        return body;
    }

    protected void submit() {
        try {
            JSONObject body = body();
            String method = extra("method").isEmpty() ? "POST" : extra("method").toUpperCase();
            JSONObject prefill = jsonExtra("item");
            String id = extra("id");
            if (id.isEmpty()) id = Json.str(prefill, "id");
            String endpoint = extra("endpoint").replace("{id}", id);
            String idempotency = "POST".equals(method) ? idempotencyKey() : null;
            Bg.Work<Object> work = () -> {
                if ("PATCH".equals(method)) return ApiClient.get(this).patch(endpoint, body);
                if ("PUT".equals(method)) return ApiClient.get(this).put(endpoint, body);
                if (idempotency == null) return ApiClient.get(this).post(endpoint, body);
                return ApiClient.get(this).post(endpoint, body, idempotency);
            };
            runApi(work, data -> {
                toast(extra("successMessage").isEmpty() ? "Saved." : extra("successMessage"));
                JSONObject result = Json.object(data);
                Intent out = new Intent();
                out.putExtra("data", result.toString());
                setResult(RESULT_OK, out);
                String next = extra("resultActivity");
                if (!next.isEmpty()) {
                    try {
                        Class<?> cls = Class.forName(next).asSubclass(Activity.class);
                        Intent i = new Intent(this, cls);
                        i.putExtra("id", Json.str(result, "id", "public_id", "ticket_no"));
                        i.putExtra("title", extra("title"));
                        i.putExtra("item", result.toString());
                        startActivity(i);
                    } catch (Exception ignored) {}
                }
                finish();
            }, () -> submit());
        } catch (AppError e) {
            showFriendlyError(e, null);
        }
    }
}
