package ai.sumedhhkumar.quantpilot;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.Manifest;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.ScrollView;

public class MainActivity extends Activity {
    private static final int REQ_CAPTURE = 4101;
    private static final int REQ_PERMISSIONS = 4102;
    private EditText url;
    private Spinner mode, broker, market;
    private TextView status;
    private Button toggle;
    private boolean waitingForPermissions = false;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        buildUi();
        android.content.SharedPreferences prefs = getSharedPreferences("quant_pilot", MODE_PRIVATE);
        url.setText(prefs.getString("stream_url", ""));
        mode.setSelection(prefs.getString("mode", "DEMO").equals("LIVE_REVIEW") ? 1 : 0);
        broker.setSelection(prefs.getString("broker", "ZERODHA").equals("ANGELONE") ? 1 : 0);
        market.setSelection(prefs.getString("underlying", "NIFTY").equals("BANKNIFTY") ? 1 : 0);
        refreshStatus();
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(28, 32, 28, 28);
        root.setBackgroundColor(0xFF0B1220);

        TextView title = new TextView(this);
        title.setText("QUANT PILOT"); title.setTextColor(0xFF66D9AD);
        title.setTextSize(25); title.setTypeface(null, Typeface.BOLD);
        root.addView(title);
        TextView sub = new TextView(this);
        sub.setText("One tap · live audio + screen/Excel reader"); sub.setTextColor(0xFFB5C4D8); sub.setTextSize(13);
        root.addView(sub);

        url = new EditText(this); url.setSingleLine(true); url.setTextColor(0xFFFFFFFF);
        url.setHintTextColor(0xFF8394AA); url.setHint("Paste today's YouTube LIVE / video Share link");
        url.setTextSize(14); url.setPadding(14, 8, 14, 8);
        root.addView(url, params(MATCH, 58));

        mode = spinner(new String[]{"DEMO · virtual money", "REAL ACCOUNT · armed only if backend LIVE_ORDERS_ENABLED"});
        root.addView(label("Mode")); root.addView(mode);
        broker = spinner(new String[]{"Zerodha", "Angel One"});
        root.addView(label("Broker")); root.addView(broker);
        market = spinner(new String[]{"NIFTY", "BANKNIFTY"});
        root.addView(label("Market")); root.addView(market);

        toggle = new Button(this); toggle.setText("START MONITORING");
        root.addView(toggle, params(MATCH, 60));
        toggle.setOnClickListener(v -> toggleCapture());

        status = new TextView(this); status.setTextColor(0xFFEAF2FF); status.setTextSize(13);
        status.setPadding(0, 20, 0, 0); root.addView(status);
        TextView note = new TextView(this);
        note.setText("Keep the Termux backend running first. Screen frames are sampled about 5 times a second (JPEG, max side 1920). Audio tries direct playback capture, then the microphone. DEMO never sends broker orders. REAL mode can send orders only when backend/.env has LIVE_ORDERS_ENABLED=true and AUTO_EXECUTE=true. Set MIRROR_BOTH_BROKERS=true to send the same signal to Zerodha and Angel One. POST /api/live/kill stops new orders immediately. Brokers reject API orders unless your IP is registered as static.");
        note.setTextColor(0xFFFFD27A); note.setTextSize(12); note.setPadding(0, 18, 0, 0); root.addView(note);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.addView(root);
        setContentView(scroll);
    }

    private static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    private LinearLayout.LayoutParams params(int w, int h) { return new LinearLayout.LayoutParams(w, h); }
    private TextView label(String s) { TextView t = new TextView(this); t.setText(s); t.setTextColor(0xFFB5C4D8); t.setTextSize(12); t.setPadding(0, 12, 0, 4); return t; }
    private Spinner spinner(String[] options) {
        Spinner s = new Spinner(this);
        ArrayAdapter<String> a = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, options);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); s.setAdapter(a); return s;
    }

    private void toggleCapture() {
        boolean active = getSharedPreferences("quant_pilot", MODE_PRIVATE).getBoolean("capture_active", false);
        if (active) {
            stopService(new Intent(this, CaptureService.class));
            getSharedPreferences("quant_pilot", MODE_PRIVATE).edit().putBoolean("capture_active", false).putString("status", "Monitoring stopped.").apply();
            refreshStatus();
        } else startCapture();
    }

    private boolean validYoutubeUrl(String raw) {
        try {
            Uri u = Uri.parse(raw);
            String h = u.getHost();
            String scheme = u.getScheme();
            if (h == null || scheme == null || !(scheme.equalsIgnoreCase("https") || scheme.equalsIgnoreCase("http"))) return false;
            h = h.toLowerCase();
            boolean hostOk = h.equals("youtube.com") || h.equals("www.youtube.com") || h.equals("m.youtube.com") || h.equals("youtu.be");
            if (!hostOk) return false;
            String path = u.getPath() == null ? "" : u.getPath();
            return (h.equals("youtu.be") && path.length() > 1) || u.getQueryParameter("v") != null || path.matches("^/(live|embed|shorts)/[A-Za-z0-9_-]{6,}.*$");
        } catch (Exception e) { return false; }
    }

    private void startCapture() {
        String stream = url.getText().toString().trim();
        if (!validYoutubeUrl(stream)) {
            status.setText("Paste one specific YouTube video / livestream Share URL (not a channel URL)."); return;
        }
        getSharedPreferences("quant_pilot", MODE_PRIVATE).edit()
                .putString("stream_url", stream)
                .putString("mode", mode.getSelectedItemPosition() == 0 ? "DEMO" : "LIVE_REVIEW")
                .putString("broker", broker.getSelectedItemPosition() == 0 ? "ZERODHA" : "ANGELONE")
                .putString("underlying", market.getSelectedItem().toString()).apply();
        java.util.ArrayList<String> missing = new java.util.ArrayList<>();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            missing.add(Manifest.permission.RECORD_AUDIO);
        }
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            missing.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (!missing.isEmpty()) {
            waitingForPermissions = true;
            requestPermissions(missing.toArray(new String[0]), REQ_PERMISSIONS);
            return;
        }
        requestProjection();
    }

    private void requestProjection() {
        MediaProjectionManager mgr = (MediaProjectionManager)getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        status.setText("Waiting for Android screen-capture approval…");
        startActivityForResult(mgr.createScreenCaptureIntent(), REQ_CAPTURE);
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request == REQ_PERMISSIONS) {
            if (waitingForPermissions && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                waitingForPermissions = false;
                // Notification permission may be denied; Android still permits an FGS notification
                // in the system task manager. Audio permission is required for the chosen fallback.
                requestProjection();
            } else {
                waitingForPermissions = false;
                status.setText("Microphone permission is required. Monitoring did not start.");
            }
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != REQ_CAPTURE) return;
        if (result != RESULT_OK || data == null) { status.setText("Screen capture was not approved. Monitoring did not start."); return; }
        Intent service = new Intent(this, CaptureService.class);
        service.putExtra("result_code", result); service.putExtra("projection_data", data);
        service.putExtra("stream_url", url.getText().toString().trim());
        service.putExtra("mode", mode.getSelectedItemPosition() == 0 ? "DEMO" : "LIVE_REVIEW");
        service.putExtra("broker", broker.getSelectedItemPosition() == 0 ? "ZERODHA" : "ANGELONE");
        service.putExtra("underlying", market.getSelectedItem().toString());
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service); else startService(service);
        getSharedPreferences("quant_pilot", MODE_PRIVATE).edit().putBoolean("capture_active", true).apply();
        status.setText("Starting capture… YouTube will open. Keep its audio on.");
        refreshStatus();
        try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url.getText().toString().trim()))); }
        catch (Exception ex) { status.setText("Capture started. Open the YouTube link manually."); }
    }

    private void refreshStatus() {
        if (status == null) return;
        android.content.SharedPreferences prefs = getSharedPreferences("quant_pilot", MODE_PRIVATE);
        String s = prefs.getString("status", "Not monitoring.");
        boolean active = prefs.getBoolean("capture_active", false);
        status.setText(s);
        if (toggle != null) toggle.setText(active ? "STOP MONITORING" : "START MONITORING");
    }

    @Override protected void onResume() { super.onResume(); refreshStatus(); }
}
