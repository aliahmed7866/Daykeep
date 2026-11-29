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
            awaitUi(scenario, "document.querySelector('dialog[open] form[data-form=item]') !== null");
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
                awaitUi(scenario,"document.querySelector('dialog[open] input[name=title]')?.value === 'Notification routing check'");
            }
        } finally { bridge.call("dispatch","DELETE","/api/items/" + id,"{}"); }
    }
}
