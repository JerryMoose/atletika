package cz.acusti.atletika;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Aplikace běží celá v telefonu: stránka je vestavěná v APK (assets/site) a data si stahuje sama
 * z online.atletika.cz (kalendář, propozice, oddíly, výsledky) a z api.met.no (počasí). Žádný vlastní server.
 * Stahování z online.atletika.cz jde přes most NativeHttp, protože ten web nepovoluje cizí původ (CORS).
 */
public class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String ALLOWED = "online.atletika.cz";
    private WebView web;
    private WebViewAssetLoader loader;
    private final ExecutorService pool = Executors.newFixedThreadPool(6);

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        loader = new WebViewAssetLoader.Builder()
                .setDomain(HOST)
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web.addJavascriptInterface(new Bridge(), "NativeHttp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                return loader.shouldInterceptRequest(r.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (HOST.equals(u.getHost())) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, u)); // cizí odkazy (propozice, výsledky, mapy) do prohlížeče
                return true;
            }
        });
        web.loadUrl("https://" + HOST + "/assets/site/index.html");
    }

    /** Volá se z JavaScriptu (window.NativeHttp.request). Odpověď se vrací přes window.__nhCb(id, status, text). */
    private class Bridge {
        @JavascriptInterface
        public void request(final int id, final String method, final String url, final String body) {
            pool.execute(new Runnable() {
                @Override
                public void run() {
                    int status = 0;
                    String text = "";
                    try {
                        URL u = new URL(url);
                        if (!"https".equals(u.getProtocol()) || !ALLOWED.equals(u.getHost())) throw new IOException("adresa není povolená");
                        HttpURLConnection c = (HttpURLConnection) u.openConnection();
                        c.setConnectTimeout(15000);
                        c.setReadTimeout(30000);
                        c.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android) AtletikaApp");
                        c.setRequestProperty("Accept-Language", "cs");
                        c.setRequestProperty("Referer", "https://" + ALLOWED + "/kalendar");
                        if ("POST".equals(method)) {
                            byte[] data = (body == null ? "" : body).getBytes("UTF-8");
                            c.setRequestMethod("POST");
                            c.setDoOutput(true);
                            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8");
                            c.setFixedLengthStreamingMode(data.length);
                            OutputStream o = c.getOutputStream();
                            o.write(data);
                            o.close();
                        }
                        status = c.getResponseCode();
                        InputStream in = status >= 400 ? c.getErrorStream() : c.getInputStream();
                        if (in != null) {
                            ByteArrayOutputStream bo = new ByteArrayOutputStream();
                            byte[] buf = new byte[16384];
                            int n;
                            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
                            in.close();
                            text = bo.toString("UTF-8");
                        }
                        c.disconnect();
                    } catch (Exception e) {
                        status = 0;
                        text = String.valueOf(e);
                    }
                    final String js = "window.__nhCb(" + id + "," + status + "," + JSONObject.quote(text) + ")";
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            web.evaluateJavascript(js, null);
                        }
                    });
                }
            });
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
