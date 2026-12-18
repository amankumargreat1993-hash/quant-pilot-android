package ai.amankumar.quantpilot;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import android.content.Intent;
import android.content.SharedPreferences;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.URI;

/**
 * QUANT PILOT Android remote-monitor companion.
 * The Windows PC runs FastAPI + local AI; this APK renders its responsive dashboard.
 * It does not capture the phone screen, run trading AI, store broker credentials or place orders.
 */
public final class MainActivity extends Activity {
    private static final String PREFS = "qp_monitor";
    private static final String KEY_SERVER = "server_url";
    private WebView webView;
    private TextView connectionLabel;
    private String serverBase = "";

    @Override public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.rgb(11, 18, 32));
        getWindow().setNavigationBarColor(Color.rgb(11, 18, 32));
        serverBase = getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_SERVER, "");
        buildLayout();
        if (serverBase.isEmpty()) showServerDialog(true); else loadDashboard();
    }

    private void buildLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(11, 18, 32));
        root.setPadding(dp(10), dp(8), dp(10), dp(6));

        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setOrientation(LinearLayout.HORIZONTAL);
        TextView title = new TextView(this);
        title.setText("QUANT PILOT");
        title.setTextColor(Color.rgb(102, 217, 173));
        title.setTextSize(18);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        top.addView(title, new LinearLayout.LayoutParams(0, dp(42), 1f));

        Button refresh = toolbarButton("Refresh");
        refresh.setOnClickListener(v -> { if (webView != null) webView.reload(); });
        top.addView(refresh);
        Button server = toolbarButton("PC server");
        server.setOnClickListener(v -> showServerDialog(false));
        top.addView(server);
        root.addView(top);

        connectionLabel = new TextView(this);
        connectionLabel.setTextColor(Color.rgb(181, 196, 216));
        connectionLabel.setTextSize(11);
        connectionLabel.setPadding(dp(2), 0, dp(2), dp(6));
        connectionLabel.setText("Connect to the Windows PC on the same private Wi-Fi network.");
        root.addView(connectionLabel);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(11, 18, 32));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadsImagesAutomatically(true);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri target = request.getUrl();
                if (isSameServer(target.toString())) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, target)); }
                catch (Exception ignored) { Toast.makeText(MainActivity.this, "Cannot open this link.", Toast.LENGTH_SHORT).show(); }
                return true;
            }
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                connectionLabel.setText("Connecting · " + serverBase);
            }
            @Override public void onPageFinished(WebView view, String url) {
                connectionLabel.setText("Monitoring Windows QUANT PILOT · " + serverBase);
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) connectionLabel.setText("PC not reachable. Check that QUANT PILOT is running and both devices share private Wi-Fi.");
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        TextView footer = new TextView(this);
        footer.setText("Remote monitor only · Demo-first · no phone screen capture");
        footer.setTextColor(Color.rgb(140, 157, 179));
        footer.setTextSize(10);
        footer.setGravity(Gravity.CENTER);
        footer.setPadding(0, dp(6), 0, 0);
        root.addView(footer);
        setContentView(root);
    }

    private Button toolbarButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextSize(10);
        b.setAllCaps(false);
        b.setMinHeight(dp(38));
        b.setMinimumHeight(dp(38));
        return b;
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private void showServerDialog(boolean firstRun) {
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setText(serverBase);
        input.setHint("http://192.168.1.25:8000");
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        TextView note = new TextView(this);
        note.setText("Enter the Windows PC's IPv4 address, not 127.0.0.1. Find it with ipconfig on Windows. Keep the phone and PC on the same trusted private Wi-Fi. Do not expose port 8000 to the internet.");
        note.setPadding(dp(4), dp(4), dp(4), dp(8));
        LinearLayout box = new LinearLayout(this);
        box.setPadding(dp(20), dp(8), dp(20), 0);
        box.setOrientation(LinearLayout.VERTICAL);
        box.addView(note);
        box.addView(input);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(firstRun ? "Connect to Windows PC" : "Change PC server")
                .setView(box)
                .setPositiveButton("Connect", null)
                .setNegativeButton(firstRun ? "Exit" : "Cancel", (d, w) -> { if (firstRun) finish(); })
                .create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String candidate = normalizeBase(input.getText().toString());
            if (candidate == null) {
                input.setError("Use http://PC-LAN-IP:8000 or a private HTTPS server URL.");
                return;
            }
            serverBase = candidate;
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_SERVER, serverBase).apply();
            dialog.dismiss();
            loadDashboard();
        }));
        dialog.show();
    }

    private String normalizeBase(String raw) {
        String value = raw == null ? "" : raw.trim().replaceAll("/+$", "");
        if (value.isEmpty() || value.length() > 180) return null;
        try {
            URI uri = new URI(value);
            if (uri.getHost() == null || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null) return null;
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
            if (scheme.equals("https")) return value;
            if (!scheme.equals("http")) return null;
            if (!isPrivateHost(uri.getHost())) return null;
            return value;
        } catch (Exception e) { return null; }
    }

    private boolean isPrivateHost(String host) {
        String h = host.toLowerCase();
        if (h.equals("localhost")) return true;
        try {
            InetAddress address = InetAddress.getByName(h);
            if (!(address instanceof Inet4Address)) return false;
            byte[] b = address.getAddress();
            int a = b[0] & 255, c = b[1] & 255;
            return a == 10 || a == 127 || (a == 192 && c == 168) || (a == 172 && c >= 16 && c <= 31);
        } catch (Exception e) { return false; }
    }

    private boolean isSameServer(String url) {
        try {
            URI base = new URI(serverBase);
            URI target = new URI(url);
            return base.getScheme().equalsIgnoreCase(target.getScheme())
                    && base.getHost().equalsIgnoreCase(target.getHost())
                    && effectivePort(base) == effectivePort(target);
        } catch (Exception e) { return false; }
    }

    private int effectivePort(URI uri) {
        if (uri.getPort() > 0) return uri.getPort();
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    private void loadDashboard() {
        if (webView == null || serverBase.isEmpty()) return;
        connectionLabel.setText("Connecting · " + serverBase);
        webView.loadUrl(serverBase + "/");
    }

    @Override public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override protected void onDestroy() {
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
