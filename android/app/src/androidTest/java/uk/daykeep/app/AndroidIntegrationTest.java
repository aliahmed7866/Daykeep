package uk.daykeep.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import static org.junit.Assert.*;

/** Real embedded-runtime checks: these run inside Android, not a desktop shim. */
@RunWith(AndroidJUnit4.class)
public class AndroidIntegrationTest {
    @Test public void recordsAndBackupUseEmbeddedPython() throws Exception {
        Context context=InstrumentationRegistry.getInstrumentation().getTargetContext();
        RuntimeBridge bridge=RuntimeBridge.get(context);
        bridge.initialize();
        JSONObject session=new JSONObject(bridge.call("dispatch","GET","/api/session","{}").toString());
        assertTrue(session.getJSONObject("body").getBoolean("authenticated"));
        JSONObject payload=new JSONObject().put("title","Android integration check").put("kind","task").put("due_date","2099-12-31").put("confirmed",true);
        JSONObject response=new JSONObject(bridge.call("dispatch","POST","/api/items",payload.toString()).toString());
        assertEquals(201,response.getInt("status"));
        String id=response.getJSONObject("body").getString("id");
        try {
            JSONObject state=new JSONObject(bridge.call("dispatch","GET","/api/state","{}").toString()).getJSONObject("body");
            assertTrue(state.getJSONObject("capabilities").getBoolean("native"));
            assertTrue(state.getJSONArray("items").toString().contains(id));
            JSONObject backup=new JSONObject(bridge.call("export_file","/api/backup").toString());
            File file=new File(backup.getString("path"));
            assertTrue(file.isFile()); assertTrue(file.length()>0); file.delete();
        } finally {bridge.call("dispatch","DELETE","/api/items/"+id,"{}");}
    }

    @Test public void bundledOcrWorksOffline() throws Exception {
        Context context=InstrumentationRegistry.getInstrumentation().getTargetContext();
        File file=new File(context.getFilesDir(),"android-ocr-test.png");
        Bitmap bitmap=Bitmap.createBitmap(1200,500,Bitmap.Config.ARGB_8888);
        Canvas canvas=new Canvas(bitmap); canvas.drawColor(Color.WHITE);
        Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);paint.setColor(Color.BLACK);paint.setTextSize(64);
        canvas.drawText("DAYKEEP RECEIPT",50,100,paint);canvas.drawText("Total GBP 12.99",50,220,paint);canvas.drawText("Due 2026-12-15",50,340,paint);
        try(FileOutputStream output=new FileOutputStream(file)){bitmap.compress(Bitmap.CompressFormat.PNG,100,output);}bitmap.recycle();
        try {String text=NativeOcr.extract(file.getAbsolutePath()); assertTrue(text,text.contains("12.99"));assertTrue(text,text.toLowerCase().contains("daykeep"));}
        finally{file.delete();}
    }

    private static String evaluate(ActivityScenario<MainActivity> scenario, String js) throws Exception {
        CountDownLatch ready = new CountDownLatch(1);
        AtomicReference<String> result = new AtomicReference<>("");
        scenario.onActivity(activity -> {
            android.webkit.WebView view = activity.webViewForTests();
            if (view == null) { ready.countDown(); return; }
            view.evaluateJavascript(js, value -> { result.set(value); ready.countDown(); });
        });
        assertTrue(ready.await(10, TimeUnit.SECONDS));
        return result.get();
    }

    private static void awaitUi(ActivityScenario<MainActivity> scenario, String condition) throws Exception {
        long deadline = android.os.SystemClock.elapsedRealtime() + 60000;
        do {
            if ("true".equals(evaluate(scenario, condition))) return;
            Thread.sleep(150);
        } while (android.os.SystemClock.elapsedRealtime() < deadline);
        fail("Daykeep screen did not satisfy " + condition + ": " + evaluate(scenario, "document.body.innerText"));
    }

    @Test public void bundledInterfaceLoadsAndNativeBridgeRenders() throws Exception {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            awaitUi(scenario, "document.body.innerText.includes('Your agenda')");
            assertTrue(evaluate(scenario, "document.body.innerText").contains("Daykeep"));
            evaluate(scenario, "document.querySelector('[data-action=add-item]').click()");
            awaitUi(scenario, "document.querySelector('dialog[open] form[data-form=quick]') !== null");
        }
    }

    @Test public void receiptCanBeFiledFromTheReviewQueue() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        RuntimeBridge bridge = RuntimeBridge.get(context);
        JSONObject payload = new JSONObject().put("filename","Filing-check.txt")
                .put("content_base64","UmVjZWlwdA==");
        String id = new JSONObject(bridge.call("dispatch","POST","/api/documents",payload.toString()).toString())
                .getJSONObject("body").getString("id");
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            awaitUi(scenario,"document.querySelector('[data-action=review-queue]') !== null");
            evaluate(scenario,"document.querySelector('[data-action=review-queue]').click()");
            evaluate(scenario,"document.querySelector('[data-action=review-document][data-id=\"" + id + "\"]').click()");
            awaitUi(scenario,"document.querySelector('dialog[open] [data-action=file-document]') !== null");
            evaluate(scenario,"document.querySelector('[data-action=file-document]').click()");
            awaitUi(scenario,"!document.querySelector('dialog[open]') && !document.querySelector('[data-action=review-document][data-id=\"" + id + "\"]')");
            String records = bridge.call("dispatch","GET","/api/documents","{}").toString();
            assertTrue(records.contains("\"reviewed\":true"));
        } finally { bridge.call("dispatch","DELETE","/api/documents/" + id,"{}"); }
    }

    @Test public void notificationOpensItsSpecificReminder() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        RuntimeBridge bridge = RuntimeBridge.get(context);
        String today = java.time.LocalDate.now(java.time.ZoneId.of("Europe/London")).toString();
        JSONObject input = new JSONObject().put("title","Notification routing check").put("due_date",today);
        String id = new JSONObject(bridge.call("dispatch","POST","/api/items",input.toString()).toString())
                .getJSONObject("body").getString("id");
        try {
            bridge.call("background_tick");
            org.json.JSONArray notes = new JSONObject(bridge.call("dispatch","GET","/api/notifications","{}").toString())
                    .getJSONObject("body").getJSONArray("notifications");
            String noteId = null;
            for (int i=0; i<notes.length(); i++) {
                if (id.equals(notes.getJSONObject(i).optString("item_id"))) noteId = notes.getJSONObject(i).getString("id");
            }
            assertNotNull(noteId);
            android.content.Intent open = new android.content.Intent(context,MainActivity.class)
                    .setAction(DaykeepWorker.OPEN_NOTIFICATIONS).putExtra("daykeep_notification_id",noteId);
            try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(open)) {
                awaitUi(scenario,"document.querySelector('dialog[open] #dialog-title')?.textContent === 'Notification routing check'");
            }
        } finally { bridge.call("dispatch","DELETE","/api/items/" + id,"{}"); }
    }
    @Test public void quickReminderShortcutSavesTomorrowAndSearchFindsIt() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        RuntimeBridge bridge = RuntimeBridge.get(context);
        android.content.Intent open = new android.content.Intent(context,MainActivity.class).setAction("uk.daykeep.app.QUICK_REMINDER");
        String title="Bring library card";
        try (ActivityScenario<MainActivity> scenario=ActivityScenario.launch(open)) {
            awaitUi(scenario,"!!document.querySelector('dialog[open] form[data-form=quick]')");
            evaluate(scenario,"document.querySelector('dialog input[name=title]').value='Bring library card'; document.querySelectorAll('[data-action=pick-date]')[1].click();document.querySelector('dialog button[type=submit]').click()");
            awaitUi(scenario,"document.querySelector('main').innerText.includes('Bring library card')");
            evaluate(scenario,"document.querySelector('[data-action=dismiss-alert-offer]')?.click();document.querySelector('[data-action=open-search]').click()");
            evaluate(scenario,"let q=document.querySelector('#find-everything');q.value='library card';q.dispatchEvent(new Event('input'))");
            awaitUi(scenario,"document.querySelector('#find-results')?.innerText.includes('Bring library card')===true");
            evaluate(scenario,"document.querySelector('.find-row').click()");
            awaitUi(scenario,"document.querySelector('dialog[open] [data-action=complete]')!==null");
            evaluate(scenario,"document.querySelector('dialog [data-action=complete]').click()");
            awaitUi(scenario,"!document.querySelector('dialog[open]')");
            org.json.JSONArray items=new JSONObject(bridge.call("dispatch","GET","/api/items","{}").toString())
                    .getJSONObject("body").getJSONArray("items");
            boolean found=false;
            for(int i=0;i<items.length();i++){
                JSONObject record=items.getJSONObject(i);
                if(title.equals(record.getString("title"))){
                    assertEquals("completed",record.getString("status"));
                    assertEquals(java.time.LocalDate.now(java.time.ZoneId.of("Europe/London")).plusDays(1).toString(),record.getString("due_date"));
                    bridge.call("dispatch","DELETE","/api/items/"+record.getString("id"),"{}");
                    found=true;
                }
            }
            assertTrue(found);
        }
    }

    @Test public void sharedLinkCreatesOnlyADraft() throws Exception {
        Context context=InstrumentationRegistry.getInstrumentation().getTargetContext();
        RuntimeBridge bridge=RuntimeBridge.get(context);
        String before=bridge.call("dispatch","GET","/api/watches","{}").toString();
        android.content.Intent share=new android.content.Intent(context,MainActivity.class)
                .setAction(android.content.Intent.ACTION_SEND).setType("text/plain")
                .putExtra(android.content.Intent.EXTRA_TEXT,"https://example.org/vacancies")
                .putExtra(android.content.Intent.EXTRA_SUBJECT,"Library jobs");
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(share)){
            awaitUi(scenario,"document.querySelector('dialog[open] input[name=url]')?.value === 'https://example.org/vacancies'");
            assertEquals("\"Library jobs\"",evaluate(scenario,"document.querySelector('dialog input[name=title]').value"));
            assertEquals(before,bridge.call("dispatch","GET","/api/watches","{}").toString());
        }
    }

    @Test public void cameraResultImportsAndOriginalCanOpenReadOnly() throws Exception {
        android.app.Instrumentation instrument=InstrumentationRegistry.getInstrumentation();
        Context context=instrument.getTargetContext();
        AtomicReference<Boolean> viewed=new AtomicReference<>(false);
        AtomicReference<String> failure=new AtomicReference<>();
        android.app.Instrumentation.ActivityMonitor camera=new android.app.Instrumentation.ActivityMonitor(){
            @Override public android.app.Instrumentation.ActivityResult onStartActivity(android.content.Intent intent){
                if(android.provider.MediaStore.ACTION_IMAGE_CAPTURE.equals(intent.getAction())){
                    android.net.Uri output=intent.getParcelableExtra(android.provider.MediaStore.EXTRA_OUTPUT);
                    try(java.io.OutputStream stream=context.getContentResolver().openOutputStream(output)){
                        Bitmap bitmap=Bitmap.createBitmap(1000,350,Bitmap.Config.ARGB_8888);
                        Canvas canvas=new Canvas(bitmap);canvas.drawColor(Color.WHITE);
                        Paint ink=new Paint(Paint.ANTI_ALIAS_FLAG);ink.setTextSize(58);ink.setColor(Color.BLACK);
                        canvas.drawText("DAYKEEP SHOP",40,100,ink);canvas.drawText("Receipt 14.95",40,210,ink);
                        assertTrue(bitmap.compress(Bitmap.CompressFormat.JPEG,90,stream));bitmap.recycle();
                    }catch(Exception e){failure.set(e.toString());}
                    return new android.app.Instrumentation.ActivityResult(android.app.Activity.RESULT_OK,null);
                }
                if(android.content.Intent.ACTION_VIEW.equals(intent.getAction()) && intent.getData()!=null
                        && (context.getPackageName()+".files").equals(intent.getData().getAuthority())){
                    try(java.io.InputStream input=context.getContentResolver().openInputStream(intent.getData())){
                        viewed.set(input.read()==0xff && input.read()==0xd8 &&
                                (intent.getFlags() & android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)!=0 &&
                                (intent.getFlags() & android.content.Intent.FLAG_GRANT_WRITE_URI_PERMISSION)==0);
                    }catch(Exception e){failure.set(e.toString());}
                    return new android.app.Instrumentation.ActivityResult(android.app.Activity.RESULT_OK,null);
                }
                return null;
            }
        };
        instrument.addMonitor(camera);
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)){
            awaitUi(scenario,"!!document.querySelector('[data-action=scan-receipt]')");
            evaluate(scenario,"document.querySelector('[data-action=scan-receipt]').click()");
            awaitUi(scenario,"document.querySelector('dialog[open]')?.innerText.includes('14.95')===true");
            evaluate(scenario,"document.querySelector('dialog [data-action=open-original]').click()");
            long deadline=android.os.SystemClock.elapsedRealtime()+10000;
            while(!viewed.get() && failure.get()==null && android.os.SystemClock.elapsedRealtime()<deadline)Thread.sleep(50);
            assertNull(failure.get());assertTrue("Original viewer received the JPEG with a read grant",viewed.get());
        }finally{instrument.removeMonitor(camera);}
    }
}
