package uk.daykeep.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Offline interface with an explicit, private bridge; there is no HTTP server. */
public final class MainActivity extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net";
    private static final String HOME = ORIGIN + "/static/index.html";
    private static final int CHOOSE_FILE=101, SAVE_FILE=102, RESTORE_FILE=103, NOTIFICATIONS=104, IMPORT_FILE=105, CAPTURE_PHOTO=106;
    private static final int MAX_UPLOAD=12*1024*1024;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private WebView web;
    private TextView message;
    private ProgressBar progress;
    private LinearLayout container;
    private ValueCallback<Uri[]> fileCallback;
    private volatile boolean trustedPage;
    private File pendingExport;
    private String pendingExportName;
    private String pendingRoute = "";
    private boolean pageReady;
    private Intent sharedIntent;
    private File cameraFile;
    private final java.util.ArrayDeque<JSONObject> entryQueue = new java.util.ArrayDeque<>();

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        container = new LinearLayout(this); container.setOrientation(LinearLayout.VERTICAL);
        container.setBackgroundColor(Color.rgb(246,247,242));
        container.setOnApplyWindowInsetsListener((view,insets)->{
            view.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        message = new TextView(this); message.setText(R.string.app_name);
        container.setGravity(android.view.Gravity.CENTER); message.setGravity(android.view.Gravity.CENTER); message.setTextSize(20); message.setTextColor(Color.rgb(16,44,50)); message.setPadding(28,44,28,28);
        progress = new ProgressBar(this);
        container.addView(message); container.addView(progress);
        setContentView(container);
        container.requestApplyInsets();
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::handleBack);
        }
        if(saved!=null) {
            String path=saved.getString("pendingExport"); if(path!=null) pendingExport=new File(path);
            pendingExportName=saved.getString("pendingExportName");
        }
        if (saved != null) {
            pendingRoute = saved.getString("notification_route", "");
            String photo = saved.getString("camera_file");
            if (photo != null) cameraFile = new File(photo);
            sharedIntent = saved.getParcelable("shared_intent");
            try {
                org.json.JSONArray queued = new org.json.JSONArray(saved.getString("entries", "[]"));
                for (int i=0; i<queued.length(); i++) entryQueue.add(queued.getJSONObject(i));
            } catch (org.json.JSONException ignored) { }
        } else { handleIntent(getIntent()); }
        executor.execute(()->{
            try { RuntimeBridge.get(this).initialize(); runOnUiThread(this::openInterface); DaykeepApp.checkSoon(this); }
            catch(Exception error) { runOnUiThread(()->{progress.setVisibility(View.GONE);message.setText("Daykeep could not open. Your stored records have not been deleted.\n\nClose the app and try again.");}); }
        });
    }

    private void openInterface() {
        if(isFinishing() || isDestroyed()) return;
        web = new WebView(this);
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true); settings.setDomStorageEnabled(false);
        settings.setAllowFileAccess(false); settings.setAllowContentAccess(true);
        settings.setAllowFileAccessFromFileURLs(false); settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false); settings.setSupportMultipleWindows(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setMediaPlaybackRequiresUserGesture(true);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        android.webkit.CookieManager.getInstance().setAcceptCookie(false);
        web.setBackgroundColor(Color.rgb(246,247,242));
        web.addJavascriptInterface(new Bridge(), "DaykeepNative");
        web.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(isTrusted(uri)) {
                    // Assets live below static/ in the APK. Root /static maps to that directory.
                    String path=uri.getPath();
                    if(path!=null && path.startsWith("/static/") && !path.contains("..")) {
                        try {
                            InputStream input=getAssets().open("static/"+path.substring(8));
                            String mime=path.endsWith(".js")?"application/javascript":path.endsWith(".css")?"text/css":path.endsWith(".svg")?"image/svg+xml":path.endsWith(".webmanifest")?"application/manifest+json":"text/html";
                            java.util.Map<String,String> headers=new java.util.HashMap<>();
                            headers.put("Cache-Control","no-store");
                            headers.put("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'");
                            headers.put("X-Content-Type-Options","nosniff");
                            return new WebResourceResponse(mime,"UTF-8",200,"OK",headers,input);
                        } catch(Exception ignored) { }
                    }
                }
                return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",Collections.emptyMap(),new ByteArrayInputStream("This content is not part of Daykeep.".getBytes(StandardCharsets.UTF_8)));
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(isTrusted(uri) && "/static/index.html".equals(uri.getPath())) return false;
                if(request.isForMainFrame() && request.hasGesture()) openExternalUrl(uri.toString());
                return true;
            }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap favicon){ trustedPage=isTrusted(Uri.parse(url)) && "/static/index.html".equals(Uri.parse(url).getPath()); pageReady=false; }
            @Override public void onPageFinished(WebView view,String url){
                if(!trustedPage) return;
                pageReady=true; message.setVisibility(View.GONE);progress.setVisibility(View.GONE);web.setVisibility(View.VISIBLE);
                route(); importSharedIntent(); flushEntries();
            }
            @Override public void onReceivedSslError(WebView view,android.webkit.SslErrorHandler handler,android.net.http.SslError error){ handler.cancel(); }
            @Override public boolean onRenderProcessGone(WebView view,android.webkit.RenderProcessGoneDetail detail){
                trustedPage=false; container.removeView(view); view.destroy(); web=null;
                message.setText(R.string.reopen_display); message.setVisibility(View.VISIBLE); message.setOnClickListener(v->openInterface()); return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params){
                if(fileCallback!=null) fileCallback.onReceiveValue(null);
                fileCallback=callback;
                Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                intent.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"application/pdf","image/png","image/jpeg","text/plain","message/rfc822","text/csv","application/csv","application/octet-stream"});
                try { startActivityForResult(intent,CHOOSE_FILE); } catch(ActivityNotFoundException e){fileCallback.onReceiveValue(null);fileCallback=null;showError("No file picker is available on this phone.");}
                return true;
            }
        });
        web.setVisibility(View.INVISIBLE);
        container.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        web.loadUrl(HOME+pendingRoute);
        pendingRoute="";
    }

    private static boolean isTrusted(Uri uri){return "https".equals(uri.getScheme()) && "appassets.androidplatform.net".equals(uri.getHost()) && (uri.getPort()==-1 || uri.getPort()==443);}
    private void callback(String id,String result){runOnUiThread(()->{if(web!=null&&trustedPage&&!isDestroyed())web.evaluateJavascript("window.DaykeepNativeResult && window.DaykeepNativeResult("+JSONObject.quote(id)+","+JSONObject.quote(result)+");",null);});}
    private void event(JSONObject value){runOnUiThread(()->{if(web!=null&&trustedPage&&!isDestroyed())web.evaluateJavascript("window.DaykeepNativeEvent && window.DaykeepNativeEvent("+JSONObject.quote(value.toString())+");",null);});}
    private void showError(String text){try{deliverEntry(new JSONObject().put("type","error").put("message",text));}catch(Exception ignored){} }
    private String errorResult(String text){try{return new JSONObject().put("status",500).put("body",new JSONObject().put("detail",text)).toString();}catch(Exception ignored){return "{\"status\":500,\"body\":{\"detail\":\"Could not finish this action\"}}";}}

    private final class Bridge {
        @JavascriptInterface public void request(String id,String method,String path,String body){
            if(!trustedPage || id==null || id.length()>100 || path==null || !path.startsWith("/api/") || path.length()>1024 || body==null || body.length()>17*1024*1024) return;
            if(!java.util.Arrays.asList("GET","POST","PATCH","DELETE").contains(method)){callback(id,errorResult("Unsupported action"));return;}
            executor.execute(() -> {
                try {
                    String result = RuntimeBridge.get(MainActivity.this).call("dispatch",method,path,body).toString();
                    callback(id,result);
                    if ("POST".equals(method) && (path.endsWith("/snooze") || path.endsWith("/undo") || path.endsWith("/complete"))) {
                        JSONObject response = new JSONObject(result);
                        if (response.getInt("status") == 200) {
                            JSONObject item = response.getJSONObject("body");
                            if (path.endsWith("/complete")) {
                                DaykeepApp.clearAlerts(MainActivity.this,item.getString("id"));
                            } else if (item.has("snoozed_until")) {
                                DaykeepApp.scheduleFollowup(MainActivity.this,item.getString("id"),item.getString("snoozed_until"));
                            }
                        }
                    }
                } catch (Exception error) { callback(id,errorResult("Could not finish this action. Open the record to check its current details.")); }
            });
        }
        @JavascriptInterface public void exportFile(String path){if(trustedPage)runOnUiThread(()->prepareExport(path));}
        @JavascriptInterface public void restoreBackup(){if(trustedPage)runOnUiThread(()->{Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip");try{startActivityForResult(intent,RESTORE_FILE);}catch(ActivityNotFoundException e){showError("No file picker is available.");}});}
        @JavascriptInterface public void scanReceipt(){ if(trustedPage)runOnUiThread(MainActivity.this::takeReceiptPhoto); }
        @JavascriptInterface public void chooseDocument(){ if(trustedPage)runOnUiThread(MainActivity.this::chooseDocument); }
        @JavascriptInterface public void viewOriginal(String id){ if(trustedPage)openOriginal(id); }
        @JavascriptInterface public void saveSharedText(String value){ if(trustedPage)importNote(value); }
        @JavascriptInterface public void requestNotifications(){
            if (trustedPage) runOnUiThread(MainActivity.this::enableAlerts);
        }
        @JavascriptInterface public void dismissAlertOffer(){
            if(trustedPage)getPreferences(MODE_PRIVATE).edit().putBoolean("alert_offer_dismissed",true).apply();
        }
        @JavascriptInterface public void openNotificationSettings(){if(trustedPage)runOnUiThread(()->openSettings(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,getPackageName())));}
        @JavascriptInterface public void openBatterySettings(){if(trustedPage)runOnUiThread(()->openSettings(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)));}
        @JavascriptInterface public void openExternal(String url){if(trustedPage)runOnUiThread(()->openExternalUrl(url));}
        @JavascriptInterface public String nativeStatus(){
            try{
                NotificationManager manager=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
                PowerManager power=(PowerManager)getSystemService(POWER_SERVICE);
                android.app.NotificationChannel channel=manager.getNotificationChannel(DaykeepApp.CHANNEL_ID);
                boolean allowed=manager.areNotificationsEnabled() && channel!=null && channel.getImportance()!=NotificationManager.IMPORTANCE_NONE && (Build.VERSION.SDK_INT<33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED);
                return new JSONObject().put("notifications_enabled",allowed).put("battery_optimization_ignored",power.isIgnoringBatteryOptimizations(getPackageName())).put("alert_offer_dismissed",getPreferences(MODE_PRIVATE).getBoolean("alert_offer_dismissed",false)).put("version",BuildConfig.VERSION_NAME).toString();
            }catch(Exception e){return "{}";}
        }
    }
    private void openSettings(Intent intent){try{startActivity(intent);}catch(ActivityNotFoundException e){try{startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+getPackageName())));}catch(ActivityNotFoundException ignored){showError("Open Daykeep in your phone’s app settings.");}}}
    private void openExternalUrl(String value){try{Uri uri=Uri.parse(value);if(!"https".equals(uri.getScheme())&&!"http".equals(uri.getScheme()))return;if(uri.getHost()==null||uri.getUserInfo()!=null)return;startActivity(new Intent(Intent.ACTION_VIEW,uri).addCategory(Intent.CATEGORY_BROWSABLE));}catch(Exception e){showError("No browser is available for this link.");}}

    private void cleanupExport(File file){
        if(file==null)return;
        try{File folder=new File(getFilesDir(),"daykeep/exports").getCanonicalFile();if(file.getCanonicalFile().getParentFile().equals(folder))file.delete();}catch(Exception ignored){}
    }
    private void prepareExport(String path){
        if(pendingExport!=null){showError("Finish saving the current file first.");return;}
        executor.execute(()->{try{
            JSONObject result=new JSONObject(RuntimeBridge.get(this).call("export_file",path).toString());
            if(result.has("error"))throw new IllegalStateException();
            File source=new File(result.getString("path")).getCanonicalFile();
            if(!source.getPath().startsWith(getFilesDir().getCanonicalPath()+File.separator)||!source.isFile())throw new IllegalStateException();
            String name=result.getString("filename"),mime=result.getString("mime");
            runOnUiThread(()->{pendingExport=source;pendingExportName=name;Intent save=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE,name);try{startActivityForResult(save,SAVE_FILE);}catch(ActivityNotFoundException e){cleanupExport(pendingExport);pendingExport=null;showError("No file saver is available on this phone.");}});
        }catch(Exception e){showError("Could not prepare this file. Check that the original still exists and try again.");}});
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        Uri uri=data==null?null:data.getData();
        if (request == IMPORT_FILE) {
            if (result == RESULT_OK && data != null) importDocuments(selectedUris(data));
            return;
        }
        if (request == CAPTURE_PHOTO) {
            File photo = cameraFile;
            cameraFile = null;
            if (photo == null) return;
            revokeUriPermission(fileUri(photo,"Receipt.jpg"), Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            if (result != RESULT_OK) { photo.delete(); return; }
            executor.execute(() -> {
                try { importLocalFile(photo,"Receipt-"+java.time.LocalDate.now()+".jpg"); }
                catch (Exception error) { showError("Could not read this photo. Use Choose file to import an image."); }
                finally { photo.delete(); }
            });
            return;
        }
        if(request==CHOOSE_FILE){if(fileCallback!=null){fileCallback.onReceiveValue(result==RESULT_OK&&uri!=null?new Uri[]{uri}:null);fileCallback=null;}return;}
        if(request==SAVE_FILE){File source=pendingExport;pendingExport=null;if(result==RESULT_OK&&uri!=null&&source!=null)executor.execute(()->{try(InputStream input=new FileInputStream(source);OutputStream out=getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new IllegalStateException();copy(input,out,Long.MAX_VALUE);runOnUiThread(()->Toast.makeText(this,"File saved",Toast.LENGTH_SHORT).show());}catch(Exception e){showError("The file could not be saved. Please choose a different location.");}finally{cleanupExport(source);}});else cleanupExport(source);return;}
        if(request==RESTORE_FILE&&result==RESULT_OK&&uri!=null){
            new AlertDialog.Builder(this).setTitle("Restore this backup?").setMessage("This replaces Daykeep’s current records with the chosen backup. Export a backup of your current records first if you want to keep them. Mailbox credentials are not included in backups.").setNegativeButton("Cancel",null).setPositiveButton("Restore",(dialog,which)->restore(uri)).show();
        }
    }
    private void restore(Uri uri){executor.execute(()->{File temporary=new File(getCacheDir(),"restore-"+System.nanoTime()+".zip");try{
        try(InputStream input=getContentResolver().openInputStream(uri);OutputStream out=new FileOutputStream(temporary)){if(input==null)throw new IllegalStateException();copy(input,out,1024L*1024*1024);}
        JSONObject response=new JSONObject(RuntimeBridge.get(this).call("restore_backup_file",temporary.getAbsolutePath()).toString());
        if(response.optInt("status",500)>=400){showError(response.optJSONObject("body")==null?"This backup could not be restored.":response.getJSONObject("body").optString("detail","This backup could not be restored."));return;}
        event(new JSONObject().put("type","restored"));
    }catch(Exception e){showError("Could not restore this backup. Your existing records are safe.");}finally{temporary.delete();}});}
    private static void copy(InputStream input,OutputStream output,long limit)throws Exception{byte[] buffer=new byte[32768];long total=0;int n;while((n=input.read(buffer))!=-1){total+=n;if(total>limit)throw new IllegalArgumentException("File is too large");output.write(buffer,0,n);}}

    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);setIntent(intent);handleIntent(intent);if(pageReady){route();importSharedIntent();}}
    private void handleIntent(Intent intent) {
        if (intent == null) return;
        if (DaykeepWorker.OPEN_NOTIFICATIONS.equals(intent.getAction())) {
            String id = intent.getStringExtra("daykeep_notification_id");
            pendingRoute = id != null && id.matches("[a-f0-9]{32}") ? "#notifications/" + id : "#notifications";
        } else if ("uk.daykeep.app.QUICK_REMINDER".equals(intent.getAction())
                || "uk.daykeep.app.SEARCH".equals(intent.getAction()) || "uk.daykeep.app.SCAN".equals(intent.getAction())) {
            String action = intent.getAction();
            String entry = action.endsWith(".SEARCH") ? "search" : action.endsWith(".SCAN") ? "scan" : "quick";
            try { deliverEntry(new JSONObject().put("type","shortcut").put("action",entry)); }
            catch (org.json.JSONException ignored) { }
        } else if (Intent.ACTION_SEND.equals(intent.getAction()) || Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) {
            sharedIntent = new Intent(intent);
        }
    }
    private void route() {
        if (web == null || pendingRoute.isEmpty()) return;
        try {
            JSONObject destination = new JSONObject().put("type", "navigate").put("view", "notifications");
            if (pendingRoute.startsWith("#notifications/"))
                destination.put("notification_id", pendingRoute.substring("#notifications/".length()));
            event(destination);
        } catch (org.json.JSONException ignored) { }
        pendingRoute = "";
    }
    private void deliverEntry(JSONObject entry) {
        runOnUiThread(() -> {
            if (isDestroyed() || isFinishing()) return;
            if (pageReady && trustedPage) event(entry);
            else entryQueue.add(entry);
        });
    }
    private void flushEntries() {
        while (!entryQueue.isEmpty()) event(entryQueue.remove());
    }
    private void chooseDocument() {
        Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true).putExtra(Intent.EXTRA_MIME_TYPES,new String[]{
                    "application/pdf","image/png","image/jpeg","text/plain","message/rfc822"});
        try { startActivityForResult(pick, IMPORT_FILE); }
        catch (ActivityNotFoundException e) { showError("No file picker is available on this phone."); }
    }
    private Uri fileUri(File file, String name) {
        return androidx.core.content.FileProvider.getUriForFile(this, getPackageName()+".files", file, name);
    }
    private void takeReceiptPhoto() {
        if (cameraFile != null) return;
        try {
            File directory = new File(getCacheDir(),"receipt-camera");
            if (!directory.isDirectory() && !directory.mkdirs()) throw new java.io.IOException();
            cameraFile = File.createTempFile("receipt-", ".jpg", directory);
            Uri output = fileUri(cameraFile, "Receipt.jpg");
            Intent camera = new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE)
                    .putExtra(android.provider.MediaStore.EXTRA_OUTPUT, output);
            camera.setClipData(android.content.ClipData.newRawUri("Receipt",output));
            camera.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            startActivityForResult(camera, CAPTURE_PHOTO);
        } catch (Exception failure) {
            if (cameraFile != null) cameraFile.delete();
            cameraFile = null;
            showError("The camera could not open. Use Choose file to add a photo.");
        }
    }
    private void openOriginal(String id) {
        if (id == null || !id.matches("[A-Za-z0-9_-]{1,128}")) return;
        executor.execute(() -> {
            try {
                JSONObject result = new JSONObject(RuntimeBridge.get(this)
                        .call("export_file","/api/documents/"+id+"/download").toString());
                File source = new File(result.getString("path")).getCanonicalFile();
                if (!new File(getFilesDir(),"daykeep/uploads").getCanonicalFile().equals(source.getParentFile())
                        || !source.isFile()) throw new java.io.IOException();
                String name = result.getString("filename");
                Uri uri = fileUri(source,name);
                Intent view = new Intent(Intent.ACTION_VIEW).setDataAndType(uri,result.getString("mime"))
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                view.setClipData(android.content.ClipData.newRawUri(name,uri));
                runOnUiThread(() -> {
                    try { startActivity(view); }
                    catch (ActivityNotFoundException error) { showError("No viewer for this file is installed. Use Save original to keep a copy."); }
                });
            } catch (Exception failure) { showError("The original could not be opened."); }
        });
    }
    private void importSharedIntent() {
        if (sharedIntent == null) return;
        Intent intent = sharedIntent;
        sharedIntent = null;
        List<Uri> uris = selectedUris(intent);
        if (!uris.isEmpty()) { importDocuments(uris); return; }
        if (Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) { showError("The sending app did not provide any files."); return; }
        CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if (text == null) return;
        String value = text.toString();
        String stripped = value.trim();
        if (stripped.length() <= 2600) {
            String[] lines = stripped.split("\\r?\\n");
            String last = lines[lines.length-1].trim();
            Uri link = Uri.parse(last);
            if (("https".equalsIgnoreCase(link.getScheme()) || "http".equalsIgnoreCase(link.getScheme()))
                    && link.getHost() != null && link.getUserInfo() == null && !last.matches(".*\\s.*") && last.length() <= 2048
                    && (lines.length==1 || (lines.length==2 && lines[0].length()<=200))) {
                String title = intent.getStringExtra(Intent.EXTRA_SUBJECT);
                if (title==null || title.trim().isEmpty()) title=lines.length==2?lines[0].trim():link.getHost();
                try { deliverEntry(new JSONObject().put("type","shared-link").put("url",last)
                        .put("title",title.substring(0,Math.min(title.length(),200))).put("text",stripped)); }
                catch (org.json.JSONException ignored) { }
                return;
            }
        }
        importNote(value);
    }
    private void importNote(String value) {
        if (value == null || value.length() > MAX_UPLOAD) { showError("This note is too large."); return; }
        executor.execute(() -> {
            try {
                deliverEntry(new JSONObject().put("type","import-started"));
                showSingleImport(readStream(new ByteArrayInputStream(value.getBytes(StandardCharsets.UTF_8)), "Shared-note.txt"));
            }
            catch (Exception error) { showError("The shared note could not be imported."); }
        });
    }
    private List<Uri> selectedUris(Intent intent) {
        LinkedHashSet<Uri> uris = new LinkedHashSet<>();
        if (Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) {
            ArrayList<Uri> streams = Build.VERSION.SDK_INT >= 33
                    ? intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri.class)
                    : intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (streams != null) for (Object stream : streams) if (stream instanceof Uri) uris.add((Uri) stream);
        } else if (Intent.ACTION_SEND.equals(intent.getAction())) {
            Object stream = Build.VERSION.SDK_INT >= 33 ? intent.getParcelableExtra(Intent.EXTRA_STREAM,Uri.class)
                    : intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (stream instanceof Uri) uris.add((Uri) stream);
        }
        if (intent.getClipData() != null) {
            for (int i=0; i<intent.getClipData().getItemCount(); i++) {
                Uri uri = intent.getClipData().getItemAt(i).getUri();
                if (uri != null) uris.add(uri);
            }
        }
        if (uris.isEmpty() && intent.getData() != null) uris.add(intent.getData());
        return new ArrayList<>(uris);
    }

    private void importDocuments(List<Uri> uris) {
        if (uris.isEmpty()) return;
        executor.execute(() -> {
            JSONArray results = new JSONArray();
            try {
                for (int i=0; i<uris.size(); i++) {
                    Uri uri = uris.get(i);
                    String name = "File " + (i+1);
                    JSONObject entry = new JSONObject();
                    deliverEntry(new JSONObject().put("type","import-started").put("index",i+1).put("total",uris.size()));
                    try {
                        if (!"content".equals(uri.getScheme())) throw new java.io.IOException();
                        try (Cursor cursor = getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)) {
                            if (cursor != null && cursor.moveToFirst() && !cursor.isNull(0)) name = cursor.getString(0);
                        }
                        if (!name.contains(".")) {
                            String ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(getContentResolver().getType(uri));
                            if (ext != null) name += "." + ext;
                        }
                        try (InputStream input = getContentResolver().openInputStream(uri)) {
                            if (input == null) throw new java.io.IOException();
                            entry = readStream(input,name);
                        }
                    } catch (Exception error) {
                        entry.put("error","Could not read this file. Choose a PDF, PNG, JPG, text file or email up to 12 MiB.");
                    }
                    entry.put("filename",name);
                    if (uris.size() == 1) { showSingleImport(entry); return; }
                    results.put(entry);
                }
                deliverEntry(new JSONObject().put("type","batch-imported").put("files",results));
            } catch (org.json.JSONException error) { showError("Open your inbox to see the documents already saved."); }
        });
    }

    private JSONObject readStream(InputStream input, String filename) throws Exception {
        File temporary = File.createTempFile("daykeep-import-", ".tmp", getCacheDir());
        try {
            try (OutputStream out = new FileOutputStream(temporary)) { copy(input,out,MAX_UPLOAD); }
            return readLocalFile(temporary, filename);
        } finally { temporary.delete(); }
    }

    private JSONObject readLocalFile(File file, String filename) throws Exception {
        JSONObject result = new JSONObject(RuntimeBridge.get(this)
                .call("import_local_document",filename,file.getAbsolutePath()).toString());
        JSONObject body = result.getJSONObject("body");
        int status = result.getInt("status");
        if (status >= 400) return new JSONObject().put("error",body.optString("detail","Could not import this document."));
        return new JSONObject().put("document_id",body.getString("id")).put("existing",status == 200);
    }

    private void showSingleImport(JSONObject entry) throws org.json.JSONException {
        if (entry.has("error")) { showError(entry.getString("error")); return; }
        deliverEntry(entry.put("type","imported"));
    }

    private void importLocalFile(File file, String filename) throws Exception {
        deliverEntry(new JSONObject().put("type","import-started"));
        showSingleImport(readLocalFile(file, filename));
    }
    private void enableAlerts() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            boolean asked = getPreferences(MODE_PRIVATE).getBoolean("asked_notifications", false);
            if (!asked || shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)) {
                getPreferences(MODE_PRIVATE).edit().putBoolean("asked_notifications", true).apply();
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATIONS);
                return;
            }
        }
        openSettings(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()));
    }
    private void notificationStatusChanged(){try{event(new JSONObject().put("type","notification-settings-changed"));}catch(Exception ignored){}}
    @Override protected void onResume(){super.onResume();notificationStatusChanged();}
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){super.onRequestPermissionsResult(code,permissions,results);if(code==NOTIFICATIONS){notificationStatusChanged();DaykeepApp.checkSoon(this);}}
    @Override public void onBackPressed(){handleBack();}
    private void handleBack(){
        if(isFinishing() || isDestroyed()) return;
        if(web!=null && trustedPage) web.evaluateJavascript(
                "window.DaykeepNativeBack ? window.DaykeepNativeBack() : false",
                value->{if(!"true".equals(value) && !isFinishing() && !isDestroyed()) finish();});
        else finish();
    }
    @Override protected void onSaveInstanceState(Bundle state){super.onSaveInstanceState(state);state.putString("notification_route",pendingRoute);state.putParcelable("shared_intent",sharedIntent);state.putString("entries",new org.json.JSONArray(entryQueue).toString());if(cameraFile!=null)state.putString("camera_file",cameraFile.getAbsolutePath());if(pendingExport!=null)state.putString("pendingExport",pendingExport.getPath());state.putString("pendingExportName",pendingExportName);}
    WebView webViewForTests(){return web;}
    @Override protected void onDestroy(){if(fileCallback!=null){fileCallback.onReceiveValue(null);fileCallback=null;}trustedPage=false;if(web!=null){web.removeJavascriptInterface("DaykeepNative");container.removeView(web);web.destroy();web=null;}executor.shutdown();super.onDestroy();}
}
