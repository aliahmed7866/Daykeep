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

    @Test public void bundledInterfaceLoadsAndNativeBridgeRenders() throws Exception {
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            String content="";
            long deadline=System.currentTimeMillis()+60000;
            while(System.currentTimeMillis()<deadline){
                CountDownLatch ready=new CountDownLatch(1);AtomicReference<String> value=new AtomicReference<>("");
                scenario.onActivity(activity->{android.webkit.WebView view=activity.webViewForTests();if(view==null){ready.countDown();return;}view.evaluateJavascript("document.body.innerText",result->{value.set(result);ready.countDown();});});
                assertTrue(ready.await(5,TimeUnit.SECONDS)); content=value.get();
                if(content.contains("Make room for")||content.contains("Your inbox"))break;
                Thread.sleep(250);
            }
            assertTrue("Bundled interface did not render: "+content,content.contains("Daykeep")&&content.contains("Make room for"));
            assertFalse(content.contains("Termux"));
        }
    }
}
