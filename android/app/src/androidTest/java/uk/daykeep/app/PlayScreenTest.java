package uk.daykeep.app;

import android.app.Instrumentation;
import android.graphics.Bitmap;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.File;
import java.io.FileOutputStream;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
import static uk.daykeep.app.AndroidIntegrationTest.*;

/** Synthetic examples in test scope only. A fresh CI emulator can also capture the storefront. */
@RunWith(AndroidJUnit4.class)
public class PlayScreenTest {
    private final Instrumentation device=InstrumentationRegistry.getInstrumentation();
    private final RuntimeBridge bridge=RuntimeBridge.get(device.getTargetContext());
    private final LocalDate day=LocalDate.now(ZoneId.of("Europe/London"));
    private final List<String> created=new ArrayList<>();

    private String add(String kind, String title, int offset, int amount, String repeat, String doc) throws Exception {
        JSONObject payload=new JSONObject().put("kind",kind).put("title",title).put("due_date",day.plusDays(offset).toString())
                .put("recurrence",repeat).put("document_id",doc);
        if(amount>=0)payload.put("amount_minor",amount);
        String id=post("/api/items",payload);
        created.add(id);
        return id;
    }
    private String post(String path,JSONObject payload) throws Exception {
        JSONObject result=new JSONObject(bridge.call("dispatch","POST",path,payload.toString()).toString());
        assertEquals(201,result.getInt("status"));
        return result.getJSONObject("body").getString("id");
    }
    private static boolean agendaPainted(Bitmap image){
        // Check the evergreen header and avoid saving an older loading frame.
        int dark=0,samples=0;
        for(int y=170;y<500;y+=10){
            for(int x=70;x<1000;x+=10){
                int rgb=image.getPixel(x,y);
                int r=(rgb>>16)&255,g=(rgb>>8)&255,b=rgb&255;
                if(r<55 && g>38 && g<115 && g-r>19 && Math.abs(g-b)<28)dark++;
                samples++;
            }
        }
        return dark>samples/5;
    }
    private void screen(ActivityScenario<MainActivity> scene,String name) throws Exception {
        assertEquals("true",evaluate(scene,"document.documentElement.scrollWidth<=window.innerWidth+1"));
        if (!"true".equals(InstrumentationRegistry.getArguments().getString("captureStore")))return;
        // The DOM may be ready while Android is still presenting the previous WebView frame.
        awaitUi(scene,"document.visibilityState==='visible' && document.fonts.status==='loaded'");
        awaitFrame(scene);
        CountDownLatch painted=new CountDownLatch(1);
        scene.onActivity(activity -> activity.webViewForTests().postVisualStateCallback(1L,
                new android.webkit.WebView.VisualStateCallback(){
                    @Override public void onComplete(long requestId){painted.countDown();}
                }));
        assertTrue("WebView paint timed out",painted.await(15,TimeUnit.SECONDS));
        device.waitForIdleSync();
        // Leave enough time for the bottom sheet and system window animations on CI.
        Thread.sleep(name.startsWith("01-")?4000:2300);
        Bitmap bitmap=device.getUiAutomation().takeScreenshot();
        assertNotNull(bitmap);
        assertEquals(1080,bitmap.getWidth());
        assertEquals(1920,bitmap.getHeight());
        if ("01-agenda".equals(name)){
            for(int attempt=1;attempt<=12 && !agendaPainted(bitmap);attempt++){
                bitmap.recycle();
                Thread.sleep(1300);
                bitmap=device.getUiAutomation().takeScreenshot();
                assertNotNull(bitmap);
            }
            assertTrue("Agenda illustration has not reached the screen",agendaPainted(bitmap));
        }
        try(FileOutputStream out=new FileOutputStream(new File(device.getTargetContext().getCacheDir(),name+".jpg"))){
            assertTrue(bitmap.compress(Bitmap.CompressFormat.JPEG,98,out));
        } finally {bitmap.recycle();}
    }

    @Test public void sampleAgendaAndPaymentReview() throws Exception {
        String text="Retailer: Willow & Co.\nLinen jacket\nTotal GBP 48.50\nReturn by "+day.plusDays(1);
        String doc=post("/api/documents",new JSONObject().put("filename","Linen jacket.txt").put("content_base64",
                android.util.Base64.encodeToString(text.getBytes(java.nio.charset.StandardCharsets.UTF_8),android.util.Base64.NO_WRAP)));
        try {
            add("task","Collect library books",0,-1,"none",null);
            String jacket=add("return","Return linen jacket",1,4850,"none",doc);
            add("bill","Home broadband",3,2800,"monthly",null);
            add("subscription","Swim club",5,1850,"monthly",null);
            add("warranty","Camera warranty",16,-1,"none",null);
            add("subscription","Reading club",9,699,"monthly",null);
            try(ActivityScenario<MainActivity> scene=ActivityScenario.launch(MainActivity.class)){
                awaitUi(scene,"document.body.innerText.includes('Return linen jacket') && document.querySelector('.day-scene')?.naturalWidth>0");
                screen(scene,"01-agenda");
                evaluate(scene,"document.querySelector('[data-action=summary-item][data-id=\""+jacket+"\"]').click()");
                awaitUi(scene,"document.querySelector('dialog[open]')?.innerText.includes('Receipt details')===true");
                screen(scene,"02-return");
                evaluate(scene,"document.querySelector('dialog [data-action=review-document]').click()");
                awaitUi(scene,"document.querySelector('.receipt-facts')?.innerText.includes('48.50')===true");
                assertEquals("1",evaluate(scene,"document.querySelectorAll('dialog .receipt-facts small').length"));
                assertEquals("0",evaluate(scene,"document.querySelectorAll('dialog .document-detail-meta').length"));
                screen(scene,"03-receipt");
                evaluate(scene,"window.DaykeepNativeBack();document.querySelector('[data-view=money]').click()");
                awaitUi(scene,"document.querySelector('main').innerText.includes('Home broadband')");
                screen(scene,"04-bills");
                evaluate(scene,"document.querySelector('main [data-action=payment-schedule]').click()");
                awaitUi(scene,"document.querySelector('dialog[open]')?.innerText.includes('Swim club')===true");
                screen(scene,"05-schedule");
                evaluate(scene,"window.DaykeepNativeBack();document.querySelector('[data-view=today]').click();document.querySelector('[data-action=add-item]').click();document.querySelector('dialog [name=title]').value='Water the plants';document.querySelectorAll('[data-action=pick-date]')[1].click();document.querySelector('dialog select[name=recurrence]').value='weekly';document.activeElement.blur()");
                awaitUi(scene,"document.querySelector('dialog select[name=recurrence]')?.value==='weekly'");
                screen(scene,"06-reminder");
            }
        } finally {
            for(String id:created)bridge.call("dispatch","DELETE","/api/items/"+id,"{}");
            bridge.call("dispatch","DELETE","/api/documents/"+doc,"{}");
        }
    }
}
