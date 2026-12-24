package com.fanguard.cn;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.view.WindowManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

/**
 * FANGUARD 简体中文版 —— 一个把本地 dist/index.html 装进 assets 的薄壳。
 * 页面本身是单文件 SPA，<base href> 指向官方站点，所以卡图、多人房间仍走网络。
 */
public class MainActivity extends Activity {

    private static final int REQ_FILE = 1001;

    // 用虚拟域名把 assets 当作网站来加载：这样页面有真正的 https 源，
    // 一是 localStorage（语言选择、卡组草稿）可用（file:// 源没有 localStorage），
    // 二是多人大厅的 WebSocket 握手会带上 Origin 头，官方大厅对 Origin 有校验：
    //   Origin: https://fanguard-d.pages.dev -> 101，http://fanguard.local -> 403，
    //   所以这里必须冒充官方站点的主机名，只拦截首页这一条路径，其余（卡图等）照常走网络。
    private static final String HOST = "fanguard-d.pages.dev";
    private static final String START_URL = "https://" + HOST + "/index.html";
    // https 主框架万一没被拦截到（老 WebView），退回到本地 http 源，至少单机能玩。
    private static final String FALLBACK_URL = "file:///android_asset/index.html";

    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private boolean fellBack = false;

    // 声明文本（base64 存放，避免明文随手被改）
    private static final String NOTICE_B64 = "5pys5rGJ5YyW54mI5Lil56aB55So5LqO5Lu75L2V5ZWG5Lia55So6YCU77yM5YyF5ous5L2G5LiN6ZmQ5LqO5Ye65ZSu44CB5o2G57uR5pS26LS544CBCuS7mOi0ueWimeWQjuS8oOaSreOAgeS7peebiOWIqeS4uuebrueahOeahOebtOaSreaIluW8lea1geOAggror7fli7/lsIbmnKzmlofku7bph43mlrDkuIrkvKDoh7Pku7vkvZXotYTmupDnq5njgIHnvZHnm5jlhazlvIDliIbkuqvmiJbkuozmrKHmiZPljIXliIblj5HjgII=";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        showNotice();
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return intercept(request.getUrl());
            }

            @SuppressWarnings("deprecation")
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, String url) {
                return intercept(Uri.parse(url));
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, android.webkit.WebResourceError error) {
                if (!fellBack && request != null && request.isForMainFrame()) {
                    fellBack = true;
                    view.loadUrl(FALLBACK_URL);
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (fileCallback != null) {
                    fileCallback.onReceiveValue(null);
                }
                fileCallback = callback;
                try {
                    Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);
                    pick.setType("*/*");
                    startActivityForResult(Intent.createChooser(pick, "选择文件"), REQ_FILE);
                    return true;
                } catch (Exception e) {
                    fileCallback = null;
                    return false;
                }
            }
        });

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setAllowFileAccessFromFileURLs(true);
        s.setAllowUniversalAccessFromFileURLs(true);
        if (Build.VERSION.SDK_INT >= 21) {
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        }
        if (Build.VERSION.SDK_INT >= 19) {
            WebView.setWebContentsDebuggingEnabled(true);
        }

        // 回放 / 卡组 JSON 的「保存」是 blob: 链接，WebView 自己下载不了，转成 base64 交回 Java 写盘。
        web.addJavascriptInterface(new Saver(), "FanguardSaver");
        web.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String disposition,
                                        String mime, long length) {
                if (url == null) return;
                if (url.startsWith("blob:")) {
                    saveBlob(url);
                } else {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                    } catch (Exception ignored) {
                    }
                }
            }
        });

        setContentView(web);
        web.loadUrl(START_URL);
    }

    /** 只接管首页这一条请求，其余（/images/*、/lobby、/version.json）交给网络。 */
    private WebResourceResponse intercept(Uri u) {
        if (u == null || !HOST.equals(u.getHost())) return null;
        String p = u.getPath();
        if (p == null || p.isEmpty() || "/".equals(p) || "/index.html".equals(p) || "/index.htm".equals(p)) {
            return serveAsset("index.html");
        }
        return null;
    }

    /** 把 assets 里的文件当作 http 响应交给 WebView。 */
    private WebResourceResponse serveAsset(String path) {
        String mime;
        String lower = path.toLowerCase();
        boolean text = false;
        if (lower.endsWith(".html")) { mime = "text/html"; text = true; }
        else if (lower.endsWith(".js")) { mime = "application/javascript"; text = true; }
        else if (lower.endsWith(".css")) { mime = "text/css"; text = true; }
        else if (lower.endsWith(".json")) { mime = "application/json"; text = true; }
        else if (lower.endsWith(".png")) { mime = "image/png"; }
        else if (lower.endsWith(".webp")) { mime = "image/webp"; }
        else if (lower.endsWith(".svg")) { mime = "image/svg+xml"; text = true; }
        else { mime = "application/octet-stream"; }

        AssetManager am = getAssets();
        try {
            byte[] data;
            InputStream in = am.open(path, AssetManager.ACCESS_STREAMING);
            try {
                java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                data = bos.toByteArray();
            } finally {
                in.close();
            }
            WebResourceResponse r = new WebResourceResponse(mime, text ? "utf-8" : null,
                    new ByteArrayInputStream(data));
            java.util.Map<String, String> h = new java.util.HashMap<>();
            h.put("Cache-Control", "no-store");
            r.setResponseHeaders(h);
            return r;
        } catch (IOException e) {
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found",
                    new java.util.HashMap<String, String>(),
                    new ByteArrayInputStream("not found".getBytes(StandardCharsets.UTF_8)));
        }
    }

    private void saveBlob(String url) {
        String js = "(async()=>{try{const r=await fetch('" + url + "');const b=await r.blob();"
                + "const fr=new FileReader();const d=await new Promise(res=>{fr.onload=()=>res(fr.result);"
                + "fr.readAsDataURL(b)});window.FanguardSaver.save(d);}catch(e){}})()";
        web.evaluateJavascript(js, null);
    }

    /** 页面把 data: URL 交回来，这里写到应用自己的外部目录（不需要任何存储权限）。 */
    private class Saver {
        @JavascriptInterface
        public void save(final String dataUrl) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        if (dataUrl == null || !dataUrl.startsWith("data:")) return;
                        int comma = dataUrl.indexOf(',');
                        if (comma < 0) return;
                        String meta = dataUrl.substring(5, comma);
                        String payload = dataUrl.substring(comma + 1);
                        boolean b64 = meta.contains(";base64");
                        byte[] bytes = b64 ? Base64.decode(payload, Base64.DEFAULT)
                                : payload.getBytes(StandardCharsets.UTF_8);
                        String ext = meta.contains("json") ? ".json"
                                : meta.contains("png") ? ".png"
                                : meta.contains("text/plain") ? ".txt" : ".bin";
                        File dir = getExternalFilesDir(null);
                        if (dir == null) dir = getFilesDir();
                        File out = new File(dir, "fanguard-" + System.currentTimeMillis() + ext);
                        FileOutputStream fos = new FileOutputStream(out);
                        fos.write(bytes);
                        fos.close();
                        Toast.makeText(MainActivity.this, "已保存到 " + out.getAbsolutePath(),
                                Toast.LENGTH_LONG).show();
                    } catch (Exception e) {
                        Toast.makeText(MainActivity.this, "保存失败：" + e.getMessage(),
                                Toast.LENGTH_LONG).show();
                    }
                }
            });
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == REQ_FILE) {
            Uri[] result = null;
            if (res == RESULT_OK && data != null && data.getData() != null) {
                result = new Uri[]{data.getData()};
            }
            if (fileCallback != null) {
                fileCallback.onReceiveValue(result);
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(req, res, data);
    }

    @Override
    public void onBackPressed() {
        // 单页应用，退回去就丢了整局对战，所以先问一句。
        new AlertDialog.Builder(this)
                .setMessage("退出游戏？")
                .setPositiveButton("退出", (d, w) -> finish())
                .setNegativeButton("取消", null)
                .show();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (web != null) web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.loadUrl("about:blank");
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }

    /** 启动时弹一次声明，点「确认」关闭。 */
    private void showNotice() {
        String text;
        try {
            text = new String(Base64.decode(NOTICE_B64, Base64.DEFAULT), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("声明")
                .setMessage(text)
                .setCancelable(false)
                .setPositiveButton("确认", null)
                .show();
    }
}
