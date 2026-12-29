package com.fanguard.cn;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.provider.DocumentsContract;
import android.content.pm.ActivityInfo;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.util.Log;
import android.view.WindowManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.widget.Toast;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.GZIPInputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * FANGUARD 简体中文（自更新版）
 *
 * 与旧版的区别：assets 里不再放「已经汉化好的 24MB 页面」，而是放一个几十 KB 的引导页
 * + 汉化补丁脚本（patch.js）+ 词典（zh_*.json）。App 启动时：
 *
 *   1. 先问官方 version.json 的版本号；与本地缓存不一致就把缓存删掉；
 *   2. 有缓存 → 直接把缓存页面当作 https://fanguard-d.pages.dev/index.html 交给 WebView；
 *   3. 没缓存 → 交给引导页：它去 /__raw 取官方原始页面，在浏览器里跑 build_zh.py 的等价补丁，
 *      把结果交回 Java 写到 files/site/index.html，然后刷新。
 *
 * 所以官方不管怎么更新，用户只要打开 App 就是最新中文版，不需要电脑、不需要重新打包。
 */
public class MainActivity extends Activity {

    private static final int REQ_FILE = 1001;
    private static final int REQ_IMPORT = 4711;   // p39-import：手动导入页面文件
    private static final int REQ_FOLDER = 4712;   // p83-replay：自选「回放/日志」保存文件夹（SAF 目录授权）

    // 虚拟域名：页面需要真正的 https 源（localStorage 可用；多人大厅还校验 Origin，
    // 只接受官方主机名，http://fanguard.local 会被大厅 403）。
    private static final String HOST = "fanguard-d.pages.dev";
    private static final String TAG = "FANGUARD";
    /** 补丁器版本：patch.js / 词典 一变就改这里，让旧缓存作废（页面版本号不变时也能重打补丁）。 */
    private static final String PATCH_VER = "p85-1100";
    /** 壳子协议版本（p82-shell 起）：2 = patch.js / guide.js / patch-ext.js / patch-rules.json 都可云端下发，
     *  并与云端 latest.json 的 minShell 握手；云端要求更高时只提示去 GitHub 下新版 APK。 */
    private static final int SHELL_API = 2;
    private static final String GITHUB_RELEASES = "https://github.com/TuRanzz/FANGUARD-cn/releases/latest";
    /**
     * 云端汉化包（与电脑版启动器同一个东西）：latest.json 只有几百字节，里面写着当前汉化包版本、
     * 官方页面版本/构建号，以及一个约 600 KB 的词典压缩包。启动时只核对版本，有新版才下这个包，
     * 23 MB 的官方页面照样从官方取一次、缓存起来给以后重打补丁用。
     */
    private static final String CDN_BASE = "https://fanguard-cn-1317896332.cos.ap-guangzhou.myqcloud.com/cn/";
    /** 屏幕方向：portrait / landscape / auto（自动旋转·测试项），存在 SharedPreferences。 */
    private static final String PREF_NAME = "fanguard";
    private static final String KEY_ORIENT = "orient";
    private static final String ORT_PORTRAIT = "portrait";
    private static final String ORT_LANDSCAPE = "landscape";
    private static final String ORT_AUTO = "auto";
    private static final String ORIGIN = "https://" + HOST;

    /**
     * 页面第二源：自建镜像上的 index.html.gz（约 4 MB）。
     * 官方页托管在 Cloudflare，国内经常只有 2 KB/s，23 MB 页面要下很久；
     * 镜像走国内 VPS，几秒就回来。构建号对不上或镜像挂了就回退官方站。
     */
    private static final String[] MIRROR_BASES = {
        "http://36.212.5.197:8888/page/",
        "http://36.212.5.197:9000/page/",
    };
    private static final String START_URL = ORIGIN + "/index.html";
    private static final String FALLBACK_URL = "file:///android_asset/index.html";

    // 声明文本（base64 存放，避免明文随手被改）
    private static final String NOTICE_B64 = "5pys5rGJ5YyW54mI5Lil56aB55So5LqO5Lu75L2V5ZWG5Lia55So6YCU77yM5YyF5ous5L2G5LiN6ZmQ5LqO5Ye65ZSu44CB5o2G57uR5pS26LS544CBCuS7mOi0ueWimeWQjuS8oOaSreOAgeS7peebiOWIqeS4uuebrueahOeahOebtOaSreaIluW8lea1geOAggror7fli7/lsIbmnKzmlofku7bph43mlrDkuIrkvKDoh7Pku7vkvZXotYTmupDnq5njgIHnvZHnm5jlhazlvIDliIbkuqvmiJbkuozmrKHmiZPljIXliIblj5HjgII=";

    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private boolean fellBack = false;
    private String orientMode = ORT_PORTRAIT;

    private File siteDir;
    private File cacheIndex;
    private File prevIndex;   // 上一份可用的汉化页（重打失败时兜底）
    private File versionFile;
    private File patchFile;
    private File rawFile;    // 官方原始页面缓存：词典更新时不用再拉 23 MB
    private File packDir;    // 云端下发的词典（优先于 assets 里内置的那份）
    private File packInfo;   // 已经把哪一版汉化包写进页面（重打成功后才会写）
    private File extFile;    // 云端扩展脚本（p37-remote）：patch.js 从 /patch-ext.js 读它注入页面
    private File extVerFile; // 已落盘的扩展脚本版本号，避免每次启动重复下载
    private File rulesFile;   // 云端锚点规则表（p64-anchors）：官方改页面时只换这份几百字节的表
    private File rulesVerFile; // 已落盘的规则表版本号
    private File patchJsFile;  // 云端补丁器（p82-shell）：files/ext/patch.js，优先于 assets/patch.js
    private File patchJsVerFile; // 已落盘的云端补丁器 sha256
    private File guideFile;    // 云端引导脚本（p82-shell）：files/ext/guide.js
    private File guideVerFile; // 已落盘的云端引导脚本 sha256
    /** 云端 latest.json 的壳子握手字段（p82-shell）。 */
    private volatile int minShellFromCloud = 0;
    private volatile String apkUrlFromCloud = null;
    private volatile String apkNoteFromCloud = null;
    private boolean shellPromptShown = false;
    private File notesFile;  // 上一版「这次更新了什么」，离线也能看
    private volatile String notesText = null;
    private String notesVer = null;
    /** 本次启动下到的新词典版本；重打成功后由 Site.save() 写进 packInfo。 */
    private volatile String pendingPack = null;
    /** 对局结束自动保存回放（p83-replay）：用户自选的 SAF 目录（持久授权），下面建 缓存文件/LOG 与 /回放 */
    private Uri replayTreeUri = null;
    private String replayLogDirId = null;
    private String replayOutDirId = null;
    /** latest.json 原文，downloadPack() 从里面取文件名和 sha256。 */
    private volatile String packMetaJson = null;
    /** 页面用了 ??= / structuredClone / Object.hasOwn，需要 Chromium 85/98/93+。
     *  低于这个版本内核会在解析阶段直接失败，表现就是空白骨架、连错误都不报。 */
    private static final int MIN_CHROME = 98;

    private String liveVersion = null;
    private volatile String liveBuild = null;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        applyOrientation();          // 先按上次选择锁方向，再建 WebView（否则会先按 Manifest 方向闪一下）
        showNotice();
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        siteDir = new File(getFilesDir(), "site");
        if (!siteDir.exists()) siteDir.mkdirs();
        cacheIndex = new File(siteDir, "index.html");
        prevIndex = new File(siteDir, "index.prev");
        versionFile = new File(siteDir, "version.txt");
        patchFile = new File(siteDir, "patch.txt");
        rawFile = new File(siteDir, "index.raw.html");
        packDir = new File(getFilesDir(), "zhpack");
        packInfo = new File(packDir, "packver.txt");
        extFile = new File(getFilesDir(), "ext/patch-ext.js");
        File extDir = extFile.getParentFile();
        if (extDir != null && !extDir.isDirectory()) extDir.mkdirs();
        extVerFile = new File(extDir, "extver.txt");
        notesFile = new File(packDir, "notes.txt");
        rulesFile = new File(extDir, "patch-rules.json");
        rulesVerFile = new File(extDir, "rulesver.txt");
        patchJsFile = new File(extDir, "patch.js");
        patchJsVerFile = new File(extDir, "patchjsver.txt");
        guideFile = new File(extDir, "guide.js");
        guideVerFile = new File(extDir, "guidever.txt");
        loadReplayFolder();

        buildWebView();
        setContentView(web);

        checkWebViewVersion();

        // 版本检查 + 汉化包核对放到后台线程，别卡启动；拿到结果再决定用缓存还是走引导页。
        new Thread(new Runnable() {
            @Override
            public void run() { checkUpdates(); }
        }).start();
    }

    /**
     * 启动时的联网校验，三步：
     *   1. 官方 version.json → 版本号 + 构建号（同版本号重发也能看出来）；
     *   2. 云端 latest.json → 汉化包版本；比已应用的新就只下 ~600 KB 的词典包；
     *   3. 任一变化（或新词典已下载）→ 删掉 patch.txt、把旧页留成 index.prev，交给引导页重打。
     * 第 3 步之后，引导页要的那份官方原始页优先从 index.raw.html 读，构建号一致就不重新下载。
     */
    private void checkUpdates() {
        final String v = fetchVersion();
        final String packVer = fetchPackVersion();       // 只读几百字节的清单
        savePackNotes();                                // 「这次更新了什么」先落盘，离线/下次启动也能看到
        final boolean extChanged = fetchExt();
        final boolean rulesChanged = fetchRules();     // 云端锚点规则（p64+）：换了也得重打一次          // 云端扩展脚本（p37+）：换了就得重打一次页面
        final boolean patchJsChanged = fetchPatchJs();  // 云端补丁器（p82-shell）：换了也得重打一次
        fetchGuide();                                  // 云端引导脚本（p82-shell）：只在重打时被加载页用到
        maybeShowShellUpdatePrompt();                  // 云端要求更新的壳子协议 → 弹窗提示去 GitHub 下新版 APK
        boolean packDownloaded = false;
        if (packVer != null) {
            String have = readText(packInfo);
            if (!packVer.equals(have)) {
                packDownloaded = downloadPack(packVer);  // 只下词典，下完先不写 packver
            }
        }
        final boolean packChanged = packDownloaded;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                liveVersion = v;
                if (v != null && cacheIndex.isFile()) {
                    String cur = readText(versionFile);
                    String curPatch = readText(patchFile);
                    // 只比版本号会漏掉「同版本重发」：联机房间按构建号指纹匹配，
                    // 旧构建会被所有房间提示「请刷新游戏」（2026-11-06）。
                    String curBuild = pageBuildId(cacheIndex);
                    boolean buildChanged = liveBuild != null && curBuild != null
                            && !liveBuild.equals(curBuild);
                    if (!v.equals(cur) || !PATCH_VER.equals(curPatch) || buildChanged || packChanged || extChanged || rulesChanged || patchJsChanged) {
                        // 版本变了 / 补丁器升级 / 词典更新：先把旧页留成 index.prev 再让引导页重打。
                        // 旧实现是直接 delete —— 重打失败（内存不足、网络断）就没有任何可用的页面，
                        // 用户会卡在空白/半成品界面（2026-11-04 1.0.71 事故）。留一份兜底。
                        patchFile.delete();
                        if (cacheIndex.isFile()) {
                            if (prevIndex.exists()) prevIndex.delete();
                            cacheIndex.renameTo(prevIndex);
                        }
                    }
                }
                web.loadUrl(START_URL);
            }
        });
    }

    /** 读缓存页里写死的构建号：new BrowserNetwork(service,"<16 hex>"）。 */
    private static String pageBuildId(File f) {
        if (f == null || !f.isFile()) return null;
        try {
            String t = new String(java.nio.file.Files.readAllBytes(f.toPath()), "UTF-8");
            java.util.regex.Matcher m = java.util.regex.Pattern
                    .compile("new BrowserNetwork\\(service,\"([0-9a-f]{16})")
                    .matcher(t);
            if (m.find()) return m.group(1);
        } catch (Throwable ignored) {
        }
        return null;
    }

    /** 从 UA 里取 Chromium 主版本号；取不到返回 0（就不提示，避免误伤定制内核）。 */
    private static int chromeMajor(String ua) {
        if (ua == null) return 0;
        int i = ua.indexOf("Chrome/");
        if (i < 0) i = ua.indexOf("Chromium/");
        if (i < 0) return 0;
        i = ua.indexOf('/', i) + 1;
        int j = i;
        while (j < ua.length() && Character.isDigit(ua.charAt(j))) j++;
        try {
            return Integer.parseInt(ua.substring(i, j));
        } catch (Exception e) {
            return 0;
        }
    }

    private void checkWebViewVersion() {
        String ua;
        try {
            ua = web.getSettings().getUserAgentString();
        } catch (Throwable t) {
            return;
        }
        final int major = chromeMajor(ua);
        if (major <= 0 || major >= MIN_CHROME) return;
        try {
            new AlertDialog.Builder(this)
                    .setTitle("手机网页内核版本太旧")
                    .setMessage("检测到系统 WebView 内核是 Chrome " + major
                            + "，本游戏页面需要 Chrome " + MIN_CHROME + " 或更高。" + "\n" + "\n"
                            + "内核太旧时，页面脚本会在解析阶段失败，表现为只剩顶栏、中间空白，"
                            + "也不会有任何报错。" + "\n" + "\n"
                            + "处理办法（任选其一）：" + "\n"
                            + "1. 在应用商店更新「Android System WebView」或 Chrome；" + "\n"
                            + "2. 部分手机可在 开发者选项 → WebView 实现 里切换成 Chrome；" + "\n"
                            + "3. 或升级手机系统 / 换一台内核较新的设备。")
                    .setPositiveButton("仍然尝试打开", null)
                    .setCancelable(false)
                    .show();
        } catch (Throwable ignored) {
        }
    }

    private void buildWebView() {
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
                if (fileCallback != null) fileCallback.onReceiveValue(null);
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

        web.addJavascriptInterface(new Site(), "VGSite");
        web.addJavascriptInterface(new Saver(), "FanguardSaver");
        web.addJavascriptInterface(new Orientation(), "FanguardOrientation");
        web.addJavascriptInterface(new Net(), "FanguardNet");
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
    }

    /** 拦截虚拟域名上的几条特殊路径；其余（卡图、/lobby、在线资源）照常走网络。 */
    private WebResourceResponse intercept(Uri u) {
        if (u == null || !HOST.equals(u.getHost())) return null;
        String p = u.getPath();
        if (p == null || p.isEmpty()) p = "/";

        // 首页：有缓存给缓存，没有就给引导页
        if ("/".equals(p) || "/index.html".equals(p) || "/index.htm".equals(p)) {
            if (cacheIndex != null && cacheIndex.isFile()) return serveFile(cacheIndex, "text/html");
            // 注意：重打补丁期间 patch.txt 被删掉，此时必须走引导页 —— 否则会一直把 index.prev 当首页，
            // 更新器等于被架空（2026-11-04 现象：启动不检查更新、直接进旧页）。
            boolean repatchPending = !(patchFile != null && patchFile.isFile());
            if (!repatchPending && prevIndex != null && prevIndex.isFile()) return serveFile(prevIndex, "text/html");
            return serveAsset("index.html");
        }
        if ("/patch.js".equals(p)) {
            // 云端补丁器（p82-shell）：files/ext/patch.js 优先；?fb=asset 强制用 APK 内置的那份兜底
            if (u.getQueryParameter("fb") != null) return serveAsset("patch.js");
            if (patchJsFile != null && patchJsFile.isFile()) return serveFile(patchJsFile, "text/javascript");
            return serveAsset("patch.js");
        }
        if ("/guide.js".equals(p)) {
            // 云端引导脚本（p82-shell）：只由加载页 fetch 后执行；没有就 404 → 加载页走内置兜底
            if (guideFile != null && guideFile.isFile()) return serveFile(guideFile, "text/javascript");
            return plain(404, "no guide");
        }
        if ("/patch-ext.js".equals(p)) {
            // 云端扩展脚本（p37-remote）：启动时由 fetchExt() 同步到 files/ext，patch.js 读它注入页面
            if (extFile != null && extFile.isFile()) return serveFile(extFile, "text/javascript");
            return plain(404, "no ext");
        }
        if ("/patch-rules.json".equals(p)) {
            // 云端锚点规则表（p64-anchors）：patch.js 启动时读它，决定每条锚点容忍几处
            if (rulesFile != null && rulesFile.isFile()) return serveFile(rulesFile, "application/json");
            return plain(404, "no rules");
        }
        if (p.startsWith("/zh/")) {
            // 云端下发的词典优先（就放在 files/zhpack），没有才用 APK 里内置的那份
            File f = new File(packDir, p.substring(4));
            if (f.isFile()) return serveFile(f, "application/json");
            return serveAsset(p.substring(1));
        }

        // 官方原始页面（引导页用来打补丁）
        if ("/__raw".equals(p)) {
            // 构建号对得上就直接用缓存下来的官方原始页 —— 词典更新（600 KB）之后重打补丁
            // 不用再把 23 MB 的页面拉一遍；构建号变了才重新下载。
            if (rawFile != null && rawFile.isFile()) {
                String rb = pageBuildId(rawFile);
                if (liveBuild != null && liveBuild.equals(rb)) return serveFile(rawFile, "text/html");
                // 断网 / 官方站不可达时 liveBuild 是 null，但本地明明有下好的原始页：信任它，别让用户卡在「更新失败」
                if (liveBuild == null && rb != null && rb.length() == 16) {
                    liveBuild = rb;
                    return serveFile(rawFile, "text/html");
                }
            }
            String html = fetchRawPage();
            if (html == null) {
                String why = lastHttpError == null ? "download failed" : lastHttpError;
                return plain(503, why);
            }
            if (html.length() > 5000000) writeText(rawFile, html);
            return textResponse("text/html", html);
        }
        if ("/__meta".equals(p)) {
            return textResponse("application/json",
                    "{\"version\":" + (liveVersion == null ? "null" : "\"" + liveVersion + "\"")
                            + ",\"cached\":" + (cacheIndex != null && cacheIndex.isFile()) + "}");
        }
        if ("/__alive".equals(p)) return plain(404, "not found");

        // Deck Log 反代：页面拿不到 CORS 时会把请求打到 <origin>/decklog-proxy/<region>/<code>
        if (p.startsWith("/decklog-proxy/")) {
            String[] seg = p.split("/");
            if (seg.length >= 4 && seg[2].length() > 0 && seg[3].length() > 0) {
                String body = decklogRelay(seg[2], seg[3]);
                if (body == null) return plain(502, "decklog unreachable");
                return textResponse("application/json", body);
            }
            return plain(400, "bad decklog path");
        }
        return null;
    }

    /** 直接向官方 Deck Log 发 POST，返回响应正文；失败返回 null。region: ja / en / en-ja。 */
    private String decklogRelay(String region, String code) {
        boolean en = "en".equals(region) || "en-ja".equals(region);
        String host = en ? "decklog-en.bushiroad.com" : "decklog.bushiroad.com";
        String api = "en-ja".equals(region) ? "app-ja" : "app";
        String url = "https://" + host + "/system/" + api + "/api/view/" + code;
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(20000);
            conn.setDoOutput(true);
            conn.setFixedLengthStreamingMode(2);
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Referer", "https://" + host + "/");
            conn.setRequestProperty("User-Agent",
                    "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36");
            java.io.OutputStream os = conn.getOutputStream();
            try { os.write(new byte[]{'{', '}'}); } finally { os.close(); }
            int code2 = conn.getResponseCode();
            InputStream in = (code2 >= 400) ? conn.getErrorStream() : conn.getInputStream();
            if (in == null) return null;
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try {
                byte[] tmp = new byte[8192];
                int n;
                while ((n = in.read(tmp)) > 0) buf.write(tmp, 0, n);
            } finally { in.close(); }
            return new String(buf.toByteArray(), "UTF-8");
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) { try { conn.disconnect(); } catch (Exception ignored) { } }
        }
    }

    private WebResourceResponse serveFile(File f, String mime) {
        try {
            byte[] data = new byte[(int) f.length()];
            FileInputStream in = new FileInputStream(f);
            try {
                int off = 0, n;
                while (off < data.length && (n = in.read(data, off, data.length - off)) > 0) off += n;
            } finally {
                in.close();
            }
            WebResourceResponse r = new WebResourceResponse(mime, "utf-8", new ByteArrayInputStream(data));
            Map<String, String> h = new HashMap<>();
            h.put("Cache-Control", "no-store");
            r.setResponseHeaders(h);
            return r;
        } catch (IOException e) {
            return plain(500, "read failed");
        }
    }

    /** 把 assets 里的文件当作 http 响应交给 WebView。 */
    private WebResourceResponse serveAsset(String path) {
        String lower = path.toLowerCase();
        String mime;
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
            InputStream in = am.open(path, AssetManager.ACCESS_STREAMING);
            byte[] data;
            try {
                ByteArrayOutputStream bos = new ByteArrayOutputStream();
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                data = bos.toByteArray();
            } finally {
                in.close();
            }
            WebResourceResponse r = new WebResourceResponse(mime, text ? "utf-8" : null,
                    new ByteArrayInputStream(data));
            Map<String, String> h = new HashMap<>();
            h.put("Cache-Control", "no-store");
            r.setResponseHeaders(h);
            return r;
        } catch (IOException e) {
            return plain(404, "not found");
        }
    }

    private WebResourceResponse plain(int code, String msg) {
        String m = code == 200 ? "text/plain" : "text/plain";
        return new WebResourceResponse(m, "utf-8", code, "X", new HashMap<String, String>(),
                new ByteArrayInputStream(msg.getBytes(StandardCharsets.UTF_8)));
    }

    private WebResourceResponse textResponse(String mime, String body) {
        WebResourceResponse r = new WebResourceResponse(mime, "utf-8",
                new ByteArrayInputStream(body.getBytes(StandardCharsets.UTF_8)));
        Map<String, String> h = new HashMap<>();
        h.put("Cache-Control", "no-store");
        r.setResponseHeaders(h);
        return r;
    }

    private String fetchVersion() {
        String json = httpGet(ORIGIN + "/version.json", 1);
        if (json == null) return null;
        Matcher m = Pattern.compile("\"version\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
        String v = m.find() ? m.group(1) : null;
        // 官方会「同版本号重发页面」，构建号（fingerprint 前 16 位）才是真正的版本标识
        try {
            Matcher fm = Pattern.compile("\"fingerprint\"\\s*:\\s*\"([0-9a-f]{16})").matcher(json);
            liveBuild = fm.find() ? fm.group(1) : null;
        } catch (Throwable ignored) {
            liveBuild = null;
        }
        return v;
    }

    /** 云端汉化包版本号（latest.json 的 patchVer）；拿不到返回 null，此时完全按老流程走。 */
    private String fetchPackVersion() {
        String json = httpGet(CDN_BASE + "latest.json?t=" + System.currentTimeMillis(), 32, 15000, 20000, 2);
        if (json == null) return null;
        packMetaJson = json;
        parseShellMeta(json);
        Matcher m = Pattern.compile("\"patchVer\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
        return m.find() ? m.group(1) : null;
    }

    /** 解析 latest.json 里的壳子握手字段（p82-shell）；老清单没有这些字段时保持默认值。 */
    private void parseShellMeta(String json) {
        try {
            Matcher m = Pattern.compile("\"minShell\"\\s*:\\s*(\\d+)").matcher(json);
            if (m.find()) minShellFromCloud = Integer.parseInt(m.group(1));
            Matcher u = Pattern.compile("\"apkUrl\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
            if (u.find()) apkUrlFromCloud = u.group(1);
            Matcher n = Pattern.compile("\"apkNote\"\\s*:\\s*\"([^\"]*)\"").matcher(json);
            if (n.find()) apkNoteFromCloud = n.group(1);
        } catch (Throwable ignored) {
        }
    }

    /** 云端要求更高的壳子协议时，弹一次提示，去 GitHub 发布页下新版 APK。 */
    private void maybeShowShellUpdatePrompt() {
        if (minShellFromCloud <= SHELL_API || shellPromptShown) return;
        shellPromptShown = true;
        final String url = (apkUrlFromCloud != null && apkUrlFromCloud.length() > 8) ? apkUrlFromCloud : GITHUB_RELEASES;
        final String msg = (apkNoteFromCloud != null && !apkNoteFromCloud.isEmpty()) ? apkNoteFromCloud
                : "云端汉化框架已升级，这个手机版 App 的框架版本太旧了。\n\n点「去下载」打开 GitHub 发布页，下载新版 APK 覆盖安装即可（卡组与存档保留，不用卸载）。";
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    new AlertDialog.Builder(MainActivity.this)
                            .setTitle("手机版框架需要更新")
                            .setMessage(msg)
                            .setPositiveButton("去下载", new android.content.DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(android.content.DialogInterface d, int w) {
                                    try {
                                        startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                                    } catch (Exception e) {
                                        toast("没有可用的浏览器，请手动打开：" + url);
                                    }
                                }
                            })
                            .setNegativeButton("稍后再说", null)
                            .setCancelable(true)
                            .show();
                } catch (Throwable ignored) {
                }
            }
        });
    }

    /** 云端补丁器（p82-shell）：latest.json 有 patchJsSha256 才拉；拉到并校验通过就覆盖 files/ext/patch.js。
     *  返回 true 表示换了新补丁器，页面要重打一次。加载页若发现云端 patch.js 没定义 __VGPATCH 会自动回退内置版。 */
    private boolean fetchPatchJs() {
        try {
            String json = packMetaJson;
            if (json == null || patchJsFile == null) return false;
            Matcher sm = Pattern.compile("\"patchJsSha256\"\\s*:\\s*\"([0-9a-f]{64})\"").matcher(json);
            if (!sm.find()) return false;
            String want = sm.group(1).toLowerCase();
            String have = readText(patchJsVerFile).trim().toLowerCase();
            if (want.equals(have) && patchJsFile.isFile()) return false;
            byte[] b = httpGetBytes(CDN_BASE + "patch.js?t=" + System.currentTimeMillis(), 2);
            if (b == null || b.length < 1000) return false;
            if (!want.equals(sha256Hex(b))) {
                lastHttpError = "补丁器校验失败";
                return false;
            }
            File dir = patchJsFile.getParentFile();
            if (dir != null && !dir.isDirectory()) dir.mkdirs();
            File tmp = new File(dir, "patch.js.new");
            if (!writeBytes(tmp, b)) return false;
            File prev = new File(dir, "patch.js.prev");
            if (patchJsFile.isFile()) {
                if (prev.exists()) prev.delete();
                patchJsFile.renameTo(prev);
            }
            if (!tmp.renameTo(patchJsFile)) {
                if (!writeBytes(patchJsFile, b)) return false;
                tmp.delete();
            }
            writeText(patchJsVerFile, want);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 云端引导脚本（p82-shell）：latest.json 有 guideSha256 才拉；拉到就写 files/ext/guide.js。
     *  它不影响已写好的页面，重打时才被加载页加载，所以不触发重打。 */
    private void fetchGuide() {
        try {
            String json = packMetaJson;
            if (json == null || guideFile == null) return;
            Matcher sm = Pattern.compile("\"guideSha256\"\\s*:\\s*\"([0-9a-f]{64})\"").matcher(json);
            if (!sm.find()) return;
            String want = sm.group(1).toLowerCase();
            String have = readText(guideVerFile).trim().toLowerCase();
            if (want.equals(have) && guideFile.isFile()) return;
            byte[] b = httpGetBytes(CDN_BASE + "guide.js?t=" + System.currentTimeMillis(), 2);
            if (b == null || b.length < 200) return;
            if (!want.equals(sha256Hex(b))) {
                lastHttpError = "引导脚本校验失败";
                return;
            }
            File dir = guideFile.getParentFile();
            if (dir != null && !dir.isDirectory()) dir.mkdirs();
            File tmp = new File(dir, "guide.js.new");
            if (!writeBytes(tmp, b)) return;
            if (!tmp.renameTo(guideFile)) {
                if (!writeBytes(guideFile, b)) return;
                tmp.delete();
            }
            writeText(guideVerFile, want);
        } catch (Throwable ignored) {
        }
    }

    private boolean writeBytes(File f, byte[] data) {
        FileOutputStream fos = null;
        try {
            fos = new FileOutputStream(f);
            fos.write(data);
            fos.flush();
            return true;
        } catch (Exception e) {
            return false;
        } finally {
            if (fos != null) { try { fos.close(); } catch (Exception ignored) { } }
        }
    }

    /**
     * 云端扩展脚本（p37-remote）：latest.json 里有 extVer / extSha256 才拉，
     * 拉到就覆盖 files/ext/patch-ext.js。返回 true 表示换了新脚本，页面得重打一次。
     * 这个通道的意义：以后加界面类功能只改云端 patch-ext.js，不用重打 APK、不用升 PATCH_VER。
     */
    private boolean fetchExt() {
        try {
            String json = packMetaJson;
            if (json == null || extFile == null) return false;
            Matcher vm = Pattern.compile("\"extVer\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
            if (!vm.find()) return false;
            String ver = vm.group(1);
            String have = readText(extVerFile);
            if (ver.equals(have) && extFile.isFile()) return false;
            Matcher sm = Pattern.compile("\"extSha256\"\\s*:\\s*\"([0-9a-f]{64})\"").matcher(json);
            String want = sm.find() ? sm.group(1).toLowerCase() : null;
            byte[] b = httpGetBytes(CDN_BASE + "patch-ext.js?t=" + System.currentTimeMillis(), 2);
            if (b == null || b.length < 32) return false;
            if (want != null && !want.equals(sha256Hex(b))) {
                lastHttpError = "扩展脚本校验失败";
                return false;
            }
            writeText(extFile, new String(b, StandardCharsets.UTF_8));
            writeText(extVerFile, ver);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /**
     * 云端锚点规则表（p64-anchors）：latest.json 里有 rulesVer / rulesSha256 才拉，
     * 拉到就覆盖 files/ext/patch-rules.json。返回 true 表示换了新规则，页面得重打一次。
     * 这个通道的意义：官方把某句复制成两处、改了函数签名，只换这份几百字节的表就够了，
     * 不用重打 APK、也不用重发整包。
     */
    private boolean fetchRules() {
        try {
            String json = packMetaJson;
            if (json == null || rulesFile == null) return false;
            Matcher vm = Pattern.compile("\"rulesVer\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
            if (!vm.find()) return false;
            String ver = vm.group(1);
            String have = readText(rulesVerFile);
            if (ver.equals(have) && rulesFile.isFile()) return false;
            Matcher sm = Pattern.compile("\"rulesSha256\"\\s*:\\s*\"([0-9a-f]{64})\"").matcher(json);
            String want = sm.find() ? sm.group(1).toLowerCase() : null;
            byte[] b = httpGetBytes(CDN_BASE + "patch-rules.json?t=" + System.currentTimeMillis(), 2);
            if (b == null || b.length < 16) return false;
            if (want != null && !want.equals(sha256Hex(b))) {
                lastHttpError = "锚点规则校验失败";
                return false;
            }
            writeText(rulesFile, new String(b, StandardCharsets.UTF_8));
            writeText(rulesVerFile, ver);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** latest.json 里的「这次更新了什么」（notesText），落盘一份，离线或下次启动也能看。 */
    private void savePackNotes() {
        try {
            String json = packMetaJson;
            if (json == null) return;
            Matcher vm = Pattern.compile("\"notes\"\\s*:\\s*\\{[^}]*\"ver\"\\s*:\\s*\"([^\"]*)\"").matcher(json);
            if (vm.find()) notesVer = vm.group(1);
            Matcher tm = Pattern.compile("\"notesText\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"").matcher(json);
            if (!tm.find()) return;
            String raw = tm.group(1);
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < raw.length(); i++) {
                char c = raw.charAt(i);
                if (c == '\\' && i + 1 < raw.length()) {
                    char n = raw.charAt(i + 1);
                    if (n == 'n') { sb.append('\n'); i++; continue; }
                    if (n == 't') { sb.append('\t'); i++; continue; }
                    if (n == 'r') { i++; continue; }
                    sb.append(n);
                    i++;
                    continue;
                }
                sb.append(c);
            }
            notesText = sb.toString();
            if (packDir.isDirectory() || packDir.mkdirs()) writeText(notesFile, notesText);
        } catch (Throwable ignored) {
        }
    }

    /**
     * 下载并解包词典（约 600 KB）。只取 zh_*.json，写进 files/zhpack；页面本体不动。
     * 版本号先不落盘 —— 等引导页真的用这份词典把页面重打成功、由 Site.save() 写入，
     * 免得「下载成功但重打失败」之后永远不再重试。
     */
    private boolean downloadPack(String ver) {
        String json = packMetaJson;
        if (json == null) return false;
        Matcher fm = Pattern.compile("\"file\"\\s*:\\s*\"([^\"]+\\.zip)\"").matcher(json);
        if (!fm.find()) return false;
        String name = fm.group(1);
        Matcher sm = Pattern.compile("\"sha256\"\\s*:\\s*\"([0-9a-f]{64})\"").matcher(json);
        String want = sm.find() ? sm.group(1).toLowerCase() : null;
        byte[] zip = httpGetBytes(CDN_BASE + name + "?t=" + System.currentTimeMillis(), 3);
        if (zip == null || zip.length < 10000) return false;
        if (want != null && !want.equals(sha256Hex(zip))) {
            lastHttpError = "汉化包校验失败";
            return false;
        }
        if (!packDir.isDirectory() && !packDir.mkdirs()) return false;
        int got = 0;
        java.util.zip.ZipInputStream zis = null;
        try {
            zis = new java.util.zip.ZipInputStream(new ByteArrayInputStream(zip));
            java.util.zip.ZipEntry e;
            byte[] buf = new byte[65536];
            while ((e = zis.getNextEntry()) != null) {
                String base = new File(e.getName()).getName();
                if (!base.startsWith("zh_") || !base.endsWith(".json")) continue;
                File out = new File(packDir, base);
                FileOutputStream fos = new FileOutputStream(out);
                try {
                    int n;
                    while ((n = zis.read(buf)) > 0) fos.write(buf, 0, n);
                } finally {
                    fos.close();
                }
                got++;
            }
        } catch (Exception ex) {
            return false;
        } finally {
            if (zis != null) { try { zis.close(); } catch (Exception ignored) { } }
        }
        if (got == 0) return false;
        pendingPack = ver;
        return true;
    }

    private static String sha256Hex(byte[] data) {
        try {
            java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
            byte[] d = md.digest(data);
            StringBuilder sb = new StringBuilder(d.length * 2);
            for (byte b : d) sb.append(String.format("%02x", b & 0xff));
            return sb.toString();
        } catch (Exception e) {
            return "";
        }
    }

    /** 二进制下载（词典包用），带重试。 */
    private byte[] httpGetBytes(String url, int tries) {
        for (int attempt = 1; attempt <= tries; attempt++) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(15000);
                c.setReadTimeout(60000);
                c.setRequestProperty("Cache-Control", "no-cache");
                c.setRequestProperty("User-Agent",
                        "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36");
                c.setInstanceFollowRedirects(true);
                if (c.getResponseCode() == 200) {
                    InputStream in = c.getInputStream();
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    try {
                        byte[] buf = new byte[65536];
                        int n;
                        while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                    } finally {
                        in.close();
                    }
                    return bos.toByteArray();
                }
                lastHttpError = "HTTP " + c.getResponseCode();
            } catch (Exception e) {
                lastHttpError = e.getClass().getSimpleName();
            } finally {
                if (c != null) { try { c.disconnect(); } catch (Exception ignored) { } }
            }
            if (attempt < tries) {
                try { Thread.sleep(1200L * attempt); } catch (InterruptedException ignored) { }
            }
        }
        return null;
    }

    /** 最近一次 httpGet 失败的真实原因（HTTP 码 / 异常名），给引导页显示，别只报一个笼统的 503。 */
    private volatile String lastHttpError = null;


    /** 取官方原始页：先试镜像（4 MB / 几秒），失败才去官方站（23 MB / 可能几 KB/s）。 */
    private String fetchRawPage() {
        String html = fetchRawPageFromMirror();
        if (html != null) return html;
        return httpGet(ORIGIN + "/");
    }

    private String fetchRawPageFromMirror() {
        if (liveBuild == null || liveBuild.length() != 16) return null;
        for (String base : MIRROR_BASES) {
            long t = System.currentTimeMillis();
            try {
                String meta = httpGet(base + "meta.json?t=" + t, 20, 5000, 8000, 1);
                if (meta == null) continue;
                // meta.json 里的 build 值就是 16 位构建号，直接找它，省掉 JSON 解析
                if (meta.indexOf(liveBuild) < 0 || meta.indexOf("build") < 0) {
                    Log.i(TAG, "mirror " + base + " is stale, fallback to origin");
                    continue;
                }
                byte[] gz = httpGetBytes(base + "index.html.gz?t=" + t, 15000, 120000, 2, 500000);
                if (gz == null) continue;
                String out = gunzip(gz);
                if (out != null && out.length() > 15000000) {
                    Log.i(TAG, "page from mirror " + base + " (" + out.length() + " chars)");
                    return out;
                }
            } catch (Exception e) {
                Log.w(TAG, "mirror " + base + " failed: " + e);
            }
        }
        return null;
    }

    private String gunzip(byte[] data) {
        try {
            GZIPInputStream zin = new GZIPInputStream(new ByteArrayInputStream(data));
            ByteArrayOutputStream bos = new ByteArrayOutputStream(data.length * 6);
            byte[] buf = new byte[65536];
            int n;
            while ((n = zin.read(buf)) > 0) bos.write(buf, 0, n);
            zin.close();
            return new String(bos.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception e) {
            Log.w(TAG, "gunzip failed: " + e);
            return null;
        }
    }

    /** 取二进制（镜像的 gz 用），与 httpGet 同款重试逻辑。 */
    private byte[] httpGetBytes(String url, int connectTimeout, int readTimeout, int tries, int minLen) {
        String reason = null;
        for (int attempt = 1; attempt <= tries; attempt++) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(connectTimeout);
                c.setReadTimeout(readTimeout);
                c.setRequestProperty("Cache-Control", "no-cache");
                c.setRequestProperty("User-Agent", "FANGUARD-cn");
                c.setInstanceFollowRedirects(true);
                int code = c.getResponseCode();
                if (code != 200) {
                    reason = "HTTP " + code;
                } else {
                    InputStream in = c.getInputStream();
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                    in.close();
                    byte[] out = bos.toByteArray();
                    if (out.length >= minLen) return out;
                    reason = "short " + out.length;
                }
            } catch (Exception e) {
                reason = e.getClass().getSimpleName();
            } finally {
                if (c != null) c.disconnect();
            }
            lastHttpError = reason;
            if (attempt < tries) {
                try { Thread.sleep(1000L * attempt); } catch (InterruptedException ignored) { }
            }
        }
        return null;
    }
    private String httpGet(String url) { return httpGet(url, 1000000); }

    private String httpGet(String url, int minLen) { return httpGet(url, minLen, 20000, 240000, 4); }

    /** minLen：最小可接受长度。version.json 只有一百多字节，必须传小值，否则会被「页面不完整」误杀。 */
    private String httpGet(String url, int minLen, int connectTimeout, int readTimeout, int tries) {
        lastHttpError = null;
        String reason = null;
        for (int attempt = 1; attempt <= tries; attempt++) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(connectTimeout);
                c.setReadTimeout(readTimeout);
                c.setRequestProperty("Cache-Control", "no-cache");
                c.setRequestProperty("User-Agent",
                        "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36");
                c.setInstanceFollowRedirects(true);
                int code = c.getResponseCode();
                if (code != 200) {
                    reason = "HTTP " + code;
                } else {
                    InputStream in = c.getInputStream();
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
                    in.close();
                    String html = new String(bos.toByteArray(), StandardCharsets.UTF_8);
                    if (html.length() >= minLen) {
                        lastHttpError = null;
                        return html;
                    }
                    reason = "内容不完整（" + html.length() + " < " + minLen + " 字符）";
                }
            } catch (Exception e) {
                reason = e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
            } finally {
                if (c != null) c.disconnect();
            }
            lastHttpError = reason;
            if (attempt < tries) {
                try { Thread.sleep(1500L * attempt); } catch (InterruptedException ignored) { }
            }
        }
        return null;
    }

    private String readText(File f) {
        try {
            if (!f.isFile()) return "";
            byte[] data = new byte[(int) f.length()];
            FileInputStream in = new FileInputStream(f);
            try {
                in.read(data);
            } finally {
                in.close();
            }
            return new String(data, StandardCharsets.UTF_8).trim();
        } catch (Exception e) {
            return "";
        }
    }

    private void writeText(File f, String s) {
        try {
            FileOutputStream fos = new FileOutputStream(f);
            fos.write(s.getBytes(StandardCharsets.UTF_8));
            fos.close();
        } catch (Exception ignored) {
        }
    }

    /** 引导页把打完补丁的整页交回来，写到私有目录，下次启动直接用。 */
    private class Site {
        @JavascriptInterface
        public String save(String html) {
            if (html == null || html.length() < 100000) return "ERR:html too small";
            File tmp = new File(siteDir, "index.tmp");
            try {
                FileOutputStream fos = new FileOutputStream(tmp);
                fos.write(html.getBytes(StandardCharsets.UTF_8));
                fos.close();
                if (cacheIndex.exists() && !cacheIndex.delete()) return "ERR:cannot delete old page";
                if (!tmp.renameTo(cacheIndex)) {
                    FileInputStream in = new FileInputStream(tmp);
                    FileOutputStream out = new FileOutputStream(cacheIndex);
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    in.close();
                    out.close();
                    tmp.delete();
                }
                writeText(versionFile, liveVersion == null ? "" : liveVersion);
                writeText(patchFile, PATCH_VER);
                // 只有这次重打真的用上了新词典，才把它记成「已应用」，否则下次启动会重下重试
                if (pendingPack != null) {
                    if (!packDir.isDirectory()) packDir.mkdirs();
                    writeText(packInfo, pendingPack);
                    pendingPack = null;
                }
                if (prevIndex != null && prevIndex.isFile()) prevIndex.delete();
                return "ok";
            } catch (OutOfMemoryError e) {
                return "ERR:内存不足";
            } catch (Exception e) {
                return "ERR:" + e.getMessage();
            }
        }

        /** 引导页重打失败时调用：把上一份能用的页面恢复回来，别让用户卡在空白页。 */
        @JavascriptInterface
        public String giveUp() {
            try {
                if (prevIndex == null || !prevIndex.isFile()) return "ERR:no prev";
                if (cacheIndex.exists() && !cacheIndex.delete()) return "ERR:cannot delete";
                if (!prevIndex.renameTo(cacheIndex)) {
                    FileInputStream in = new FileInputStream(prevIndex);
                    FileOutputStream out = new FileOutputStream(cacheIndex);
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    in.close();
                    out.close();
                    prevIndex.delete();
                }
                // 关键：这里绝不能写成当前 PATCH_VER，否则下次启动会误以为「已是最新」，
                // 用户看到的就是「APK 升级了但页面还是旧版」。留空让下次启动重新重打。
                if (patchFile != null) patchFile.delete();
                writeText(versionFile, "");
                final String why = lastHttpError == null ? "下载失败" : lastHttpError;
                runOnUiThread(new Runnable() {
                    public void run() {
                        tip("这次汉化更新没成功，已回退到旧页面；下次打开会自动重试。（" + why + "）");
                    }
                });
                return "ok";
            } catch (Exception e) {
                return "ERR:" + e.getMessage();
            }
        }

        @JavascriptInterface
        public String state() {
            return "{\"version\":" + (liveVersion == null ? "null" : "\"" + liveVersion + "\"")
                    + ",\"cached\":" + cacheIndex.isFile() + "}";
        }
    }

    private void saveBlob(String url) {
        String js = "(async()=>{try{const r=await fetch('" + url + "');const b=await r.blob();"
                + "const fr=new FileReader();const d=await new Promise(res=>{fr.onload=()=>res(fr.result);"
                + "fr.readAsDataURL(b)});window.FanguardSaver.save(d);}catch(e){}})()";
        web.evaluateJavascript(js, null);
    }

    /** 页面把 data: URL 交回来，这里写到应用自己的外部目录（不需要任何存储权限）。 */
    private static byte[] decodeDataUrl(String dataUrl) {
        if (dataUrl == null || !dataUrl.startsWith("data:")) return null;
        int comma = dataUrl.indexOf(',');
        if (comma < 0) return null;
        String meta = dataUrl.substring(5, comma);
        String payload = dataUrl.substring(comma + 1);
        return meta.contains(";base64") ? Base64.decode(payload, Base64.DEFAULT)
                : payload.getBytes(StandardCharsets.UTF_8);
    }

    private static String sanitizeFileName(String name) {
        String n = (name == null || name.trim().isEmpty()) ? ("fanguard-" + System.currentTimeMillis()) : name.trim();
        n = n.replace('\\', '_').replace('/', '_').replace(':', '_').replace('*', '_')
             .replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_');
        if (n.length() > 90) n = n.substring(n.length() - 90);
        return n;
    }

    /** 写到系统「下载/FANGUARD」，返回给用户看的路径；失败返回 null。 */
    private String writeToDownloads(String name, byte[] bytes, String mime) {
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                android.content.ContentValues cv = new android.content.ContentValues();
                cv.put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME, name);
                cv.put(android.provider.MediaStore.MediaColumns.MIME_TYPE, mime);
                cv.put(android.provider.MediaStore.MediaColumns.RELATIVE_PATH,
                        android.os.Environment.DIRECTORY_DOWNLOADS + "/FANGUARD");
                cv.put(android.provider.MediaStore.MediaColumns.IS_PENDING, 1);
                Uri uri = getContentResolver().insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                if (uri == null) return null;
                java.io.OutputStream os = getContentResolver().openOutputStream(uri);
                if (os == null) return null;
                os.write(bytes);
                os.close();
                cv.clear();
                cv.put(android.provider.MediaStore.MediaColumns.IS_PENDING, 0);
                getContentResolver().update(uri, cv, null, null);
                return "下载/FANGUARD/" + name + "（文件管理器→下载→FANGUARD）";
            }
            File dir = new File(android.os.Environment.getExternalStoragePublicDirectory(
                    android.os.Environment.DIRECTORY_DOWNLOADS), "FANGUARD");
            if (!dir.exists() && !dir.mkdirs()) dir = getExternalFilesDir(null);
            File out = new File(dir, name);
            java.io.FileOutputStream fos = new java.io.FileOutputStream(out);
            fos.write(bytes);
            fos.close();
            return out.getAbsolutePath();
        } catch (Exception e) {
            try {
                File dir = getExternalFilesDir(null);
                if (dir == null) return null;
                File out = new File(dir, name);
                java.io.FileOutputStream fos = new java.io.FileOutputStream(out);
                fos.write(bytes);
                fos.close();
                return out.getAbsolutePath();
            } catch (Exception e2) {
                return null;
            }
        }
    }

    /* ---------------- 对局结束自动保存回放（p83-replay） ----------------
     * 网页把导出的回放 blob 以 base64 交给 saveReplay()，这里写进用户自选目录（SAF 持久授权）下的
     * 「FANGUARD汉化版 缓存文件/回放」；页面日志写进同级「LOG」文件夹（一天一个文件）。 */

    private void loadReplayFolder() {
        try {
            String s = getSharedPreferences(PREF_NAME, MODE_PRIVATE).getString("replay_tree", "");
            if (s != null && s.length() > 0) replayTreeUri = Uri.parse(s);
        } catch (Throwable ignored) { }
    }

    private String docChildId(Uri tree, String parentId, String name) {
        Cursor c = null;
        try {
            Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parentId);
            c = getContentResolver().query(children,
                    new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME},
                    null, null, null);
            if (c != null) {
                while (c.moveToNext()) {
                    if (name != null && name.equals(c.getString(1))) return c.getString(0);
                }
            }
        } catch (Throwable ignored) {
        } finally {
            if (c != null) { try { c.close(); } catch (Throwable ignored2) { } }
        }
        return null;
    }

    /** 在 parentId 下找名为 name 的子目录，没有就用 createDocument 建一个。 */
    private String findOrCreateDir(Uri tree, String parentId, String name) {
        try {
            String have = docChildId(tree, parentId, name);
            if (have != null) return have;
            Uri parent = DocumentsContract.buildDocumentUriUsingTree(tree, parentId);
            Uri made = DocumentsContract.createDocument(getContentResolver(), parent,
                    DocumentsContract.Document.MIME_TYPE_DIR, name);
            return made == null ? null : DocumentsContract.getDocumentId(made);
        } catch (Throwable t) {
            return null;
        }
    }

    /** 确保 <所选目录>/FANGUARD汉化版 缓存文件/{LOG,回放} 两目录存在。 */
    private boolean ensureReplayDirs() {
        if (replayTreeUri == null) loadReplayFolder();
        if (replayTreeUri == null) return false;
        try {
            if (replayLogDirId != null && replayOutDirId != null) return true;
            String treeId = DocumentsContract.getTreeDocumentId(replayTreeUri);
            String cacheId = findOrCreateDir(replayTreeUri, treeId, "FANGUARD汉化版 缓存文件");
            if (cacheId == null) return false;
            replayLogDirId = findOrCreateDir(replayTreeUri, cacheId, "LOG");
            replayOutDirId = findOrCreateDir(replayTreeUri, cacheId, "回放");
            return replayLogDirId != null && replayOutDirId != null;
        } catch (Throwable t) {
            return false;
        }
    }

    /* JSON 字符串转义（供 evalJavascript 回调 / JS 桥接返回值使用） */
    private static String jsonQuote(String s) {
        if (s == null) return "\"\"";
        StringBuilder sb = new StringBuilder(s.length() + 16);
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"': sb.append("\\\""); break;
                case '\\': sb.append("\\\\"); break;
                case '\n': sb.append("\\n"); break;
                case '\r': sb.append("\\r"); break;
                case '\t': sb.append("\\t"); break;
                default:
                    if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                    else sb.append(c);
            }
        }
        sb.append('"');
        return sb.toString();
    }

    private void replayFolderResult(final boolean ok, final String msg) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (web == null) return;
                try {
                    web.evaluateJavascript("window.__fgReplayFolderResult && window.__fgReplayFolderResult("
                            + (ok ? "true" : "false") + "," + jsonQuote(msg == null ? "" : msg) + ");", null);
                } catch (Throwable ignored) { }
            }
        });
    }

    private void replaySavedResult(final boolean ok, final String msg) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (web == null) return;
                try {
                    web.evaluateJavascript("window.__fgReplaySaved && window.__fgReplaySaved("
                            + (ok ? "true" : "false") + "," + jsonQuote(msg == null ? "" : msg) + ");", null);
                } catch (Throwable ignored) { }
            }
        });
    }

    private void doChooseReplayFolder() {
        try {
            Intent it = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
            it.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                    | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
            startActivityForResult(it, REQ_FOLDER);
        } catch (Throwable t) {
            replayFolderResult(false, "无法打开文件夹选择器：" + t.getMessage());
        }
    }

    private void doSaveReplay(final String name, final String b64) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                String err = null;
                String saved = null;
                try {
                    if (!ensureReplayDirs()) throw new IllegalStateException("还没有选择回放保存文件夹");
                    byte[] bytes = Base64.decode(b64 == null ? "" : b64, Base64.DEFAULT);
                    if (bytes == null || bytes.length == 0) throw new IllegalStateException("回放数据为空");
                    String safe = sanitizeFileName(name);
                    String mime = safe.endsWith(".gz") ? "application/gzip" : "application/json";
                    if (docChildId(replayTreeUri, replayOutDirId, safe) != null) {
                        String stem = safe, ext = "";
                        int dot = safe.lastIndexOf('.');
                        if (dot > 0) { stem = safe.substring(0, dot); ext = safe.substring(dot); }
                        safe = stem + "_" + (System.currentTimeMillis() % 100000) + ext;
                    }
                    Uri parent = DocumentsContract.buildDocumentUriUsingTree(replayTreeUri, replayOutDirId);
                    Uri made = DocumentsContract.createDocument(getContentResolver(), parent, mime, safe);
                    if (made == null) throw new IllegalStateException("创建回放文件失败");
                    java.io.OutputStream os = getContentResolver().openOutputStream(made, "w");
                    if (os == null) throw new IllegalStateException("写入回放文件失败");
                    try {
                        os.write(bytes);
                        os.flush();
                    } finally {
                        try { os.close(); } catch (Throwable ignored) { }
                    }
                    saved = safe;
                } catch (Throwable t) {
                    err = t.getMessage() == null ? ("" + t) : t.getMessage();
                }
                if (err == null) replaySavedResult(true, saved);
                else replaySavedResult(false, err);
            }
        }).start();
    }

    private void doAppendReplayLog(String text) {
        try {
            if (text == null) return;
            if (!ensureReplayDirs()) return;
            String day = new java.text.SimpleDateFormat("yyyyMMdd", java.util.Locale.US).format(new java.util.Date());
            String fn = "fanguard_" + day + ".log";
            Uri docUri;
            String docId = docChildId(replayTreeUri, replayLogDirId, fn);
            if (docId == null) {
                Uri parent = DocumentsContract.buildDocumentUriUsingTree(replayTreeUri, replayLogDirId);
                docUri = DocumentsContract.createDocument(getContentResolver(), parent, "text/plain", fn);
            } else {
                docUri = DocumentsContract.buildDocumentUriUsingTree(replayTreeUri, docId);
            }
            if (docUri == null) return;
            java.io.OutputStream os = getContentResolver().openOutputStream(docUri, "wa");
            if (os == null) return;
            try {
                String line = text.length() > 4000 ? text.substring(0, 4000) : text;
                os.write((line + "\n").getBytes(StandardCharsets.UTF_8));
                os.flush();
            } finally {
                try { os.close(); } catch (Throwable ignored) { }
            }
        } catch (Throwable ignored) { }
    }

    private void toast(String msg) {
        tip(msg);
    }

    /** 无图标的轻提示：系统 Toast 在 Android 12+ 会强制带应用图标，这里自己画一个胶囊。 */
    private android.view.View tipView;

    private void tip(final CharSequence msg) {
        try {
            final android.view.ViewGroup root =
                    (android.view.ViewGroup) findViewById(android.R.id.content);
            if (root == null) throw new IllegalStateException("no content view");
            if (tipView != null) {
                root.removeView(tipView);
                tipView = null;
            }
            final android.widget.TextView tv = new android.widget.TextView(this);
            tv.setText(msg);
            tv.setTextSize(14f);
            tv.setTextColor(0xFF1B2430);
            tv.setPadding(dp(18), dp(11), dp(18), dp(11));
            tv.setMaxWidth((int) (getResources().getDisplayMetrics().widthPixels * 0.86));
            android.graphics.drawable.GradientDrawable bg =
                    new android.graphics.drawable.GradientDrawable();
            bg.setColor(0xFFF2F5FA);
            bg.setCornerRadius(dp(26));
            tv.setBackground(bg);
            tv.setElevation(dp(6));
            tv.setAlpha(0f);
            android.widget.FrameLayout.LayoutParams lp = new android.widget.FrameLayout.LayoutParams(
                    android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                    android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                    android.view.Gravity.BOTTOM | android.view.Gravity.CENTER_HORIZONTAL);
            lp.bottomMargin = dp(110);
            root.addView(tv, lp);
            tipView = tv;
            tv.animate().alpha(1f).setDuration(120).start();
            tv.postDelayed(new Runnable() {
                public void run() {
                    try {
                        tv.animate().alpha(0f).setDuration(220).withEndAction(new Runnable() {
                            public void run() {
                                try {
                                    if (tipView == tv) {
                                        ((android.view.ViewGroup) tv.getParent()).removeView(tv);
                                        tipView = null;
                                    }
                                } catch (Exception ignored) {
                                }
                            }
                        }).start();
                    } catch (Exception ignored) {
                    }
                }
            }, 2200);
        } catch (Exception e) {
            Toast.makeText(MainActivity.this, msg, Toast.LENGTH_LONG).show();
        }
    }

    // ---------------- 屏幕方向 ----------------

    /** 读出上次选择并套用到当前 Activity（启动时调一次）。 */
    private void applyOrientation() {
        SharedPreferences sp = getSharedPreferences(PREF_NAME, MODE_PRIVATE);
        orientMode = sp.getString(KEY_ORIENT, ORT_PORTRAIT);
        if (!ORT_LANDSCAPE.equals(orientMode) && !ORT_AUTO.equals(orientMode)) {
            orientMode = ORT_PORTRAIT;
        }
        setRequestedOrientation(flagFor(orientMode));
    }

    private static int flagFor(String mode) {
        if (ORT_AUTO.equals(mode)) return ActivityInfo.SCREEN_ORIENTATION_FULL_USER;
        if (ORT_LANDSCAPE.equals(mode)) return ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE;
        return ActivityInfo.SCREEN_ORIENTATION_PORTRAIT;
    }

    /** 设置面板里的「屏幕方向」下拉：get 读当前值，set 立刻写偏好并转屏。 */
    private class Orientation {
        @JavascriptInterface
        public String get() {
            return orientMode;
        }

        @JavascriptInterface
        public void set(final String mode) {
            final String m = (mode == null) ? "" : mode.trim();
            if (!ORT_PORTRAIT.equals(m) && !ORT_LANDSCAPE.equals(m) && !ORT_AUTO.equals(m)) return;
            getSharedPreferences(PREF_NAME, MODE_PRIVATE).edit().putString(KEY_ORIENT, m).apply();
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    orientMode = m;
                    setRequestedOrientation(flagFor(m));
                    toast(ORT_AUTO.equals(m) ? "屏幕方向：自动旋转（测试项）"
                            : (ORT_LANDSCAPE.equals(m) ? "屏幕方向：横屏" : "屏幕方向：竖屏"));
                }
            });
        }
    }

    /**
     * Deck Log 代抓：decklog.bushiroad.com 不返回 CORS 头，WebView 里 fetch 一定被拦，
     * 所以由 Java 侧发同样的 POST，把 {status, body} 原样回给页面。
     * 只放行 decklog*.bushiroad.com，避免变成任意地址代理。
     */
    private class Net {
        @JavascriptInterface
        public String post(String url) {
            Uri parsed;
            try { parsed = Uri.parse(url); } catch (Exception e) { parsed = null; }
            String host = (parsed == null) ? null : parsed.getHost();
            if (host == null || !(host.equals("decklog.bushiroad.com") || host.equals("decklog-en.bushiroad.com"))) {
                return "{\"error\":\"host not allowed\"}";
            }
            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(url).openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(20000);
                conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(2);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("Accept", "application/json");
                conn.setRequestProperty("Referer", "https://" + host + "/");
                conn.setRequestProperty("User-Agent",
                        "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36");
                java.io.OutputStream os = conn.getOutputStream();
                try { os.write(new byte[]{'{', '}'}); } finally { os.close(); }
                int code = conn.getResponseCode();
                InputStream in = (code >= 400) ? conn.getErrorStream() : conn.getInputStream();
                String text = "";
                if (in != null) {
                    ByteArrayOutputStream buf = new ByteArrayOutputStream();
                    try {
                        byte[] tmp = new byte[8192];
                        int n;
                        while ((n = in.read(tmp)) > 0) buf.write(tmp, 0, n);
                        text = new String(buf.toByteArray(), "UTF-8");
                    } finally { in.close(); }
                }
                return "{\"status\":" + code + ",\"body\":" + quoteJson(text) + "}";
            } catch (Exception e) {
                return "{\"error\":" + quoteJson(String.valueOf(e)) + "}";
            } finally {
                if (conn != null) { try { conn.disconnect(); } catch (Exception ignored) { } }
            }
        }

        /** 手动导入页面（p39-import）：页面「汉化版工具」里的按钮调这里，打开系统文件选择器。 */
        @JavascriptInterface
        public void importPage() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() { pickPageFile(); }
            });
        }

        private String quoteJson(String s) {
            if (s == null) return "\"\"";
            StringBuilder sb = new StringBuilder(s.length() + 16);
            sb.append('"');
            for (int i = 0; i < s.length(); i++) {
                char c = s.charAt(i);
                switch (c) {
                    case '"': sb.append("\\\""); break;
                    case '\\': sb.append("\\\\"); break;
                    case '\n': sb.append("\\n"); break;
                    case '\r': sb.append("\\r"); break;
                    case '\t': sb.append("\\t"); break;
                    default:
                        if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                        else sb.append(c);
                }
            }
            sb.append('"');
            return sb.toString();
        }
    }

    /* ===== p39-import：手动导入官方页面文件（.html / .html.gz / .zip） ===== */

    /** 弹系统文件选择器。 */
    private void pickPageFile() {
        try {
            Intent it = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            it.addCategory(Intent.CATEGORY_OPENABLE);
            it.setType("*/*");
            startActivityForResult(it, REQ_IMPORT);
        } catch (Throwable e) {
            toast("打不开文件选择器：" + e.getMessage());
        }
    }

    /**
     * 把选中的文件当成官方原始页面：判魔数（gz / zip / 纯文本）→ 校验构建号 →
     * 留旧页备份、写 index.raw.html → 强制 liveBuild 指向新页 → 删 patch.txt 让引导页重打。
     *
     * 为什么必须自己设 liveBuild：intercept("/__raw") 只有在 liveBuild 与本地 raw 的构建号
     * 相同时才肯交出本地文件，否则会去联网重新下载 —— 断网时导入就白做了。
     */
    private void doImport(Uri uri) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() { toast("正在读取页面文件…"); }
        });
        String html;
        String build;
        try {
            byte[] raw = readAllBytes(uri);
            if (raw == null || raw.length < 1000000) {
                importFail("文件太小（" + (raw == null ? 0 : raw.length) + " 字节），不像是官方页面");
                return;
            }
            html = decodePage(raw);
            if (html == null) { importFail("解压失败，压缩包可能不完整"); return; }
            if (html.length() < 5000000) {
                importFail("内容不像官方页面（只有 " + html.length() + " 字符）");
                return;
            }
            build = buildIdOf(html);
            if (build == null || build.length() != 16) {
                importFail("认不出页面构建号，这不是 FANGUARD 的页面文件");
                return;
            }
        } catch (Throwable e) {
            importFail("读取失败：" + e);
            return;
        }
        try {
            String ver = versionOf(html);
            if (ver == null) ver = readText(versionFile);
            // 别人给的「已经汉化好的页面」直接当成品用：再对它跑一遍补丁会因为 CSP 已改过而整页失败。
            boolean finished = html.contains("<!--FGC-TRACKER-->")
                    || html.contains("id=\"fgct-js\"")
                    || html.contains("fgct-style");
            if (finished) {
                if (cacheIndex.isFile()) {
                    if (prevIndex.exists()) prevIndex.delete();
                    cacheIndex.renameTo(prevIndex);
                }
                writeText(cacheIndex, html);
                if (ver != null && ver.length() > 0) writeText(versionFile, ver);
                writeText(patchFile, PATCH_VER);
                liveBuild = build;
                liveVersion = ver;
                Log.i(TAG, "import finished page " + build + " (" + html.length() + " chars)");
                final String fb = build;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        toast("已导入汉化好的页面（构建号 " + fb + "），直接可用");
                        web.loadUrl(START_URL + "?v=" + System.currentTimeMillis());
                    }
                });
                return;
            }
            if (cacheIndex.isFile()) {
                if (prevIndex.exists()) prevIndex.delete();
                cacheIndex.renameTo(prevIndex);
            }
            writeText(rawFile, html);
            if (ver != null && ver.length() > 0) writeText(versionFile, ver);
            liveBuild = build;
            liveVersion = ver;
            patchFile.delete();
            Log.i(TAG, "import page " + build + " (" + html.length() + " chars)");
            final String b = build;
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    toast("已导入构建号 " + b + "，正在重打汉化…");
                    web.loadUrl(START_URL);
                }
            });
        } catch (Throwable e) {
            importFail("写入失败：" + e);
        }
    }

    private void importFail(final String msg) {
        Log.w(TAG, "import failed: " + msg);
        runOnUiThread(new Runnable() {
            @Override
            public void run() { toast(msg); }
        });
    }

    /** 整份读进内存（25 MB 级）。 */
    private byte[] readAllBytes(Uri uri) throws IOException {
        InputStream in = getContentResolver().openInputStream(uri);
        if (in == null) return null;
        try {
            ByteArrayOutputStream buf = new ByteArrayOutputStream(1 << 20);
            byte[] tmp = new byte[65536];
            int n;
            while ((n = in.read(tmp)) > 0) buf.write(tmp, 0, n);
            return buf.toByteArray();
        } finally {
            try { in.close(); } catch (Exception ignored) { }
        }
    }

    /** 按魔数识别：gz(1f 8b) / zip(PK 03 04) / 纯文本。返回页面 HTML。 */
    private String decodePage(byte[] raw) {
        try {
            if (raw.length > 2 && (raw[0] & 0xFF) == 0x1F && (raw[1] & 0xFF) == 0x8B) {
                return gunzip(raw);
            }
            if (raw.length > 4 && raw[0] == 'P' && raw[1] == 'K' && raw[2] == 3 && raw[3] == 4) {
                ZipInputStream zin = new ZipInputStream(new ByteArrayInputStream(raw));
                try {
                    ZipEntry e;
                    byte[] best = null;
                    while ((e = zin.getNextEntry()) != null) {
                        if (e.isDirectory()) continue;
                        String nm = e.getName() == null ? "" : e.getName().toLowerCase();
                        if (!(nm.endsWith(".html") || nm.endsWith(".htm"))) continue;
                        ByteArrayOutputStream buf = new ByteArrayOutputStream(1 << 20);
                        byte[] tmp = new byte[65536];
                        int n;
                        while ((n = zin.read(tmp)) > 0) buf.write(tmp, 0, n);
                        byte[] cur = buf.toByteArray();
                        if (best == null || cur.length > best.length) best = cur;
                    }
                    return best == null ? null : new String(best, StandardCharsets.UTF_8);
                } finally {
                    try { zin.close(); } catch (Exception ignored) { }
                }
            }
            return new String(raw, StandardCharsets.UTF_8);
        } catch (Throwable e) {
            Log.w(TAG, "decode page failed: " + e);
            return null;
        }
    }

    private static String buildIdOf(String html) {
        Matcher m = Pattern.compile("new BrowserNetwork\\(service,\"([0-9a-f]{16})").matcher(html);
        if (m.find()) return m.group(1);
        // 1.0.96 起官方改成单 module 大包：new BrowserNetwork(service,__build.fingerprint)
        Matcher m2 = Pattern.compile("__build\\s*=\\s*\\{\\s*fingerprint\\s*:\\s*\"([0-9a-f]{16})").matcher(html);
        if (m2.find()) return m2.group(1);
        Matcher m3 = Pattern.compile("vanguard-browser-([0-9a-f]{16})").matcher(html);
        if (m3.find()) return m3.group(1);
        return null;
    }

    private static String versionOf(String html) {
        Matcher m = Pattern.compile("\"version\"\\s*:\\s*\"(\\d+\\.\\d+\\.\\d+)\"").matcher(html);
        return m.find() ? m.group(1) : null;
    }

    /** 页面导出（卡组 json / 全部卡组 zip）：写到系统「下载/FANGUARD」，文件管理器能直接看到。 */
    private class Saver {
        @JavascriptInterface
        public void saveFile(final String name, final String dataUrl) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        byte[] bytes = decodeDataUrl(dataUrl);
                        if (bytes == null) { toast("导出失败：数据为空"); return; }
                        String safe = sanitizeFileName(name);
                        String mime = safe.endsWith(".zip") ? "application/zip"
                                : safe.endsWith(".png") ? "image/png"
                                : safe.endsWith(".txt") ? "text/plain" : "application/json";
                        String where = writeToDownloads(safe, bytes, mime);
                        toast(where == null ? ("已导出：" + safe) : ("已导出到 " + where));
                    } catch (Exception e) {
                        toast("导出失败：" + e.getMessage());
                    }
                }
            });
        }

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
                        tip("已保存到 " + out.getAbsolutePath());
                    } catch (Exception e) {
                        tip("保存失败：" + e.getMessage());
                    }
                }
            });
        }

        /* p83-replay：对局结束自动保存回放。回放写进自选目录的「FANGUARD汉化版 缓存文件/回放」，
           页面日志写进同级「LOG」。 */
        @JavascriptInterface
        public String getReplayFolderState() {
            try {
                if (ensureReplayDirs()) {
                    return "{\"ok\":true,\"label\":" + jsonQuote("FANGUARD汉化版 缓存文件") + "}";
                }
            } catch (Throwable ignored) { }
            return "{\"ok\":false}";
        }

        @JavascriptInterface
        public void chooseReplayFolder() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() { doChooseReplayFolder(); }
            });
        }

        @JavascriptInterface
        public void saveReplay(final String name, final String base64Data) {
            doSaveReplay(name, base64Data);
        }

        @JavascriptInterface
        public void appendLog(final String text) {
            doAppendReplayLog(text);
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == REQ_FOLDER) {
            try {
                if (res == RESULT_OK && data != null && data.getData() != null) {
                    Uri tree = data.getData();
                    int flags = data.getFlags() & (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                    try { getContentResolver().takePersistableUriPermission(tree, flags); } catch (Throwable ignored) { }
                    replayTreeUri = tree;
                    replayLogDirId = null;
                    replayOutDirId = null;
                    getSharedPreferences(PREF_NAME, MODE_PRIVATE).edit().putString("replay_tree", tree.toString()).apply();
                    final boolean ok = ensureReplayDirs();
                    replayFolderResult(ok, ok ? "FANGUARD汉化版 缓存文件" : "没建成文件夹，请换一个位置再选");
                } else {
                    replayFolderResult(false, "已取消");
                }
            } catch (Throwable t) {
                replayFolderResult(false, t.getMessage() == null ? "选择文件夹失败" : t.getMessage());
            }
            return;
        }
        if (req == REQ_IMPORT) {
            Uri pick = null;
            if (res == RESULT_OK && data != null) {
                if (data.getData() != null) {
                    pick = data.getData();
                } else if (data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                    pick = data.getClipData().getItemAt(0).getUri();
                }
            }
            if (pick != null) {
                final Uri u = pick;
                new Thread(new Runnable() {
                    @Override
                    public void run() { doImport(u); }
                }).start();
            }
            return;
        }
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
    private String appVersion() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    /** 长文本弹窗：正文放进可滚动的 TextView，小屏幕也能看全，不会被裁掉。 */
    private void showScrollDialog(String title, String body, String button, final Runnable next) {
        try {
            android.widget.TextView tv = new android.widget.TextView(this);
            tv.setText(body);
            tv.setTextSize(15f);
            tv.setTextColor(0xffe8eef7);
            tv.setTextIsSelectable(true);
            tv.setLineSpacing(dp(4), 1f);
            int pad = dp(18);
            tv.setPadding(pad, dp(8), pad, dp(2));
            android.widget.ScrollView sv = new android.widget.ScrollView(this);
            sv.addView(tv);
            final AlertDialog dlg = new AlertDialog.Builder(this)
                    .setTitle(title)
                    .setView(sv)
                    .setCancelable(false)
                    .setPositiveButton(button, null)
                    .create();
            if (next != null) {
                dlg.setOnShowListener(new android.content.DialogInterface.OnShowListener() {
                    @Override
                    public void onShow(android.content.DialogInterface d) {
                        ((AlertDialog) d).getButton(android.content.DialogInterface.BUTTON_POSITIVE)
                                .setOnClickListener(new android.view.View.OnClickListener() {
                                    @Override
                                    public void onClick(android.view.View v) {
                                        dlg.dismiss();
                                        next.run();
                                    }
                                });
                    }
                });
            }
            dlg.show();
        } catch (Throwable ignored) {
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void showNotice() {
        String text;
        try {
            text = new String(Base64.decode(NOTICE_B64, Base64.DEFAULT), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return;
        }
        showScrollDialog("声明 · v" + appVersion(), text + "\n\n汉化补丁：" + PATCH_VER, "确认", new Runnable() {
            @Override
            public void run() {
                showPackNotice();
            }
        });
    }

    /** 和电脑版启动器里那段「关于联网校验汉化包」同一份说明，手机上也弹一次。 */
    private void showPackNotice() {
        String body = "这个功能目前是实验性的：启动时只向云端核对一次汉化包版本"
                + "（一个几百字节的 latest.json），有新版才下载约 600 KB 的词典，"
                + "23 MB 的游戏页面仍然由你从官方获取（取到过一次就存在手机里，之后重打补丁不再重下）。"
                + "\n" + "\n"
                + "· 请正常使用，不要频繁刷取。" + "\n"
                + "· 校园网 / 公司内网可能拦截外网请求；取不到更新属于网络环境问题，"
                + "可以先找已经更新好的朋友要一份现成的 APK。" + "\n"
                + "· 除汉化文本或启动器本身出问题，本整合包一般不会重新分发。" + "\n"
                + "· 如果官方更新方式变了、导致取不到新包，会重新打包修复这个问题。"
                + "\n" + "\n"
                + "内置汉化包：" + PATCH_VER
                + (readText(packInfo).isEmpty() ? "" : "（已应用云端包 " + readText(packInfo) + "）");
        showScrollDialog("关于联网校验汉化包", body, "知道了", new Runnable() {
            @Override
            public void run() {
                showPackNotes();
            }
        });
    }

    /** 第三屏：这一版汉化包到底改了什么（数据来自云端 latest.json 的 notesText）。 */
    private void showPackNotes() {
        String t = notesText;
        if (t == null || t.trim().isEmpty()) t = readText(notesFile);
        if (t == null || t.trim().isEmpty()) return;
        String title = "这次汉化包更新了什么";
        if (notesVer != null && !notesVer.isEmpty()) title = title + " · " + notesVer;
        showScrollDialog(title, t + "\n\n完整历史见电脑版包里的 使用说明 / 更新日志。", "开始游戏", null);
    }
}
