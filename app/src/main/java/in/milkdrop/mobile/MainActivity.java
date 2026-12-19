package in.milkdrop.mobile;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.webkit.*;
import android.widget.*;
import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;
import org.json.JSONObject;
import org.json.JSONException;
import java.io.OutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

public final class MainActivity extends ComponentActivity {
    private static final String HOME = BuildConfig.SERVER_URL;
    private static final String ORIGIN = HOME.substring(0, HOME.length() - 1);
    private WebView web;
    private final CloudApi api = new CloudApi();
    private LinearLayout offline;
    private ProgressBar loading;
    private boolean failed;
    private byte[] pendingDocument;
    private GeolocationPermissions.Callback gps;
    private String gpsOrigin;

    private boolean trusted(String url) {
        return ORIGIN.equals(url) || (url != null && url.startsWith(HOME));
    }

    private final ActivityResultLauncher<String[]> location = registerForActivityResult(
        new ActivityResultContracts.RequestMultiplePermissions(), result -> finishLocation(hasLocation()));
    private final ActivityResultLauncher<String> png = registerForActivityResult(
        new ActivityResultContracts.CreateDocument("image/png"), this::saveFile);
    private final ActivityResultLauncher<String> csv = registerForActivityResult(
        new ActivityResultContracts.CreateDocument("text/csv"), this::saveFile);
    private final ActivityResultLauncher<ScanOptions> qr = registerForActivityResult(
        new ScanContract(), result -> {
            String code = result.getContents();
            if (code == null || !trusted(web.getUrl())) return;
            if (!code.matches("[A-Z0-9]{10}")) {
                notice("Invalid Milk Drop group code");
                return;
            }
            web.evaluateJavascript("document.getElementById('groupCode')?.setAttribute('value',"
                + JSONObject.quote(code) + "); if(document.getElementById('groupCode'))"
                + "document.getElementById('groupCode').value=" + JSONObject.quote(code), null);
        });

    @Override @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.pine));
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets pad = insets.getInsets(WindowInsetsCompat.Type.systemBars()
                    | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            view.setPadding(pad.left, pad.top, pad.right, pad.bottom);
            return insets;
        });
        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(255,249,239));
        root.addView(web);
        loading = new ProgressBar(this);
        root.addView(loading, new FrameLayout.LayoutParams(-2,-2, Gravity.CENTER));
        offline = offlineScreen();
        root.addView(offline);
        setContentView(root);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setGeolocationEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onGeolocationPermissionsShowPrompt(String origin,
                    GeolocationPermissions.Callback callback) {
                if (!trusted(origin) || !trusted(web.getUrl()) || gps != null) {
                    callback.invoke(origin, false, false);
                    return;
                }
                gpsOrigin = origin;
                gps = callback;
                if (hasLocation()) finishLocation(true);
                else location.launch(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION,
                        Manifest.permission.ACCESS_FINE_LOCATION});
            }
            @Override public void onGeolocationPermissionsHidePrompt() { finishLocation(false); }
        });
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "MilkDropAndroid", Collections.singleton(ORIGIN),
                (view, message, source, main, reply) -> {
                    if (!main || !trusted(source.toString()) || !trusted(view.getUrl())) return;
                    String data = message.getData();
                    if (BuildConfig.BUNDLED && api.accept(data, result -> runOnUiThread(() -> {
                        if (!isDestroyed() && trusted(view.getUrl())) reply.postMessage(result);
                    }))) return;
                    handleRequest(data);
                });
        }
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (failed || !trusted(web.getUrl())) { finish(); return; }
                web.evaluateJavascript("""
                    (() => {
                        if(typeof closeCheckout==='function' && closeCheckout())return true
                        const dialog=document.querySelector('dialog[open]');
                        if(dialog){dialog.close();return true}
                        if(typeof signup!=='undefined' && signup){changeAuth(false);return true}
                        if(typeof page!=='undefined' && page!=='Today'){go('Today');return true}
                        return false
                    })()
                    """, done -> {
                        if (!"true".equals(done)) {
                            if (web.canGoBack()) web.goBack(); else finish();
                        }
                    });
            }
        });
        connect();
    }

    private void connect() {
        failed = false;
        offline.setVisibility(View.GONE);
        loading.setVisibility(View.VISIBLE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl(HOME);
    }
    private LinearLayout offlineScreen() {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setGravity(Gravity.CENTER);
        panel.setBackgroundColor(Color.rgb(255,249,239));
        TextView text = new TextView(this);
        text.setTextColor(getColor(R.color.pine));
        text.setTextSize(18);
        text.setGravity(Gravity.CENTER);
        text.setPadding(50, 30, 50, 50);
        text.setText("Milk Drop\n\nCouldn’t connect to the server.\nസെർവറുമായി ബന്ധപ്പെടാനായില്ല."
                + (HOME.startsWith("http:") ? "\n\nStart the local demo server and run\nadb reverse tcp:5050 tcp:5050" : ""));
        panel.addView(text);
        Button retry = new Button(this);
        retry.setText("Retry  ·  വീണ്ടും ശ്രമിക്കുക");
        retry.setOnClickListener(v -> connect());
        panel.addView(retry);
        return panel;
    }

    private final class Client extends WebViewClient {
        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (!BuildConfig.BUNDLED || !trusted(request.getUrl().toString())) return null;
            if (request.isForMainFrame() && HOME.equals(request.getUrl().toString())) {
                try {
                    return new WebResourceResponse("text/html", "UTF-8", getAssets().open("index.html"));
                } catch (IOException ignored) { }
            }
            return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                    Collections.emptyMap(), null);
        }
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest r) {
            Uri url = r.getUrl();
            if (!r.isForMainFrame()) return !"https".equals(url.getScheme()) && !trusted(url.toString());
            if (trusted(url.toString())) return false;
            if (!r.hasGesture()) return true;
            String scheme = url.getScheme();
            Intent intent;
            if ("tel".equals(scheme)) intent = new Intent(Intent.ACTION_DIAL,url);
            else if ("https".equals(scheme) || "upi".equals(scheme))
                intent = new Intent(Intent.ACTION_VIEW,url).addCategory(Intent.CATEGORY_BROWSABLE);
            else return true;
            try { startActivity(intent); }
            catch (ActivityNotFoundException e) { notice("No app available for this link"); }
            return true;
        }
        @Override public void onPageStarted(WebView v, String url, Bitmap icon) {
            if (!trusted(url)) { v.stopLoading(); showFailure(); }
        }
        @Override public void onPageFinished(WebView v, String url) {
            loading.setVisibility(View.GONE);
            if (!failed && trusted(url)) CookieManager.getInstance().flush();
        }
        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError error) {
            if (r.isForMainFrame()) showFailure();
        }
        @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse resp) {
            if (r.isForMainFrame()) showFailure();
        }
        private void showFailure() {
            failed = true;
            web.setVisibility(View.INVISIBLE);
            loading.setVisibility(View.GONE);
            offline.setVisibility(View.VISIBLE);
        }
    }

    private boolean hasLocation() {
        return checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }
    private void finishLocation(boolean granted) {
        GeolocationPermissions.Callback pending = gps;
        gps = null;
        if (pending != null) pending.invoke(gpsOrigin, granted && trusted(web.getUrl()), false);
    }
    private void handleRequest(String value) {
        if (value == null || value.length() > 2_000_000 || pendingDocument != null) return;
        try {
            JSONObject request = new JSONObject(value);
            switch (request.getString("type")) {
                case "scan":
                    qr.launch(new ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                            .setOrientationLocked(false).setBeepEnabled(false)
                            .setPrompt("Milk Drop  •  Scan group QR"));
                    break;
                case "qr":
                    String image = request.getString("data");
                    if (!image.startsWith("iVBORw0KGgo")) return;
                    pendingDocument = Base64.decode(image,Base64.DEFAULT);
                    png.launch("MilkDrop-group.png");
                    break;
                case "csv":
                    pendingDocument = request.getString("data").getBytes(StandardCharsets.UTF_8);
                    csv.launch("MilkDrop-bill.csv");
                    break;
            }
        } catch (JSONException | IllegalArgumentException | ActivityNotFoundException e) {
            pendingDocument = null;
            notice("Could not open this action");
        }
    }
    private void saveFile(Uri destination) {
        byte[] bytes = pendingDocument;
        pendingDocument = null;
        if (destination == null) return;
        if (bytes == null) { notice("Please download again"); return; }
        new Thread(() -> {
            try (OutputStream out = getContentResolver().openOutputStream(destination)) {
                if (out == null) throw new IOException();
                out.write(bytes);
            } catch (IOException | SecurityException e) {
                runOnUiThread(() -> notice("Unable to save file"));
                return;
            }
            runOnUiThread(() -> notice("Saved  ·  സേവ് ചെയ്തു"));
        }).start();
    }
    private void notice(String text) { Toast.makeText(this, text, Toast.LENGTH_SHORT).show(); }
    @Override protected void onDestroy() {
        finishLocation(false);
        api.close();
        web.stopLoading();
        ((android.view.ViewGroup)web.getParent()).removeView(web);
        web.destroy();
        super.onDestroy();
    }
}
