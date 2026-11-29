package uk.daykeep.app;

import android.content.Context;
import android.system.Os;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import org.json.JSONObject;

/** One embedded engine per process; Python owns record and restore locking. */
public final class RuntimeBridge {
    private static RuntimeBridge instance;
    private final Context context;
    private PyObject module;
    private RuntimeBridge(Context context) { this.context = context.getApplicationContext(); }
    public static synchronized RuntimeBridge get(Context context) {
        if (instance == null) instance = new RuntimeBridge(context);
        return instance;
    }
    public synchronized void initialize() {
        if (module != null) return;
        try { Os.setenv("DAYKEEP_ANDROID", "1", true); }
        catch (Exception e) { throw new IllegalStateException("Could not prepare local storage", e); }
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
        PyObject candidate = Python.getInstance().getModule("daykeep.mobile");
        try {
            JSONObject result = new JSONObject(candidate.callAttr("initialize", new File(context.getFilesDir(), "daykeep").getAbsolutePath()).toString());
            if (result.optInt("status", 500) != 200 || result.optJSONObject("body") == null || !result.getJSONObject("body").optBoolean("ready"))
                throw new IllegalStateException("Could not open local records");
        } catch (org.json.JSONException error) { throw new IllegalStateException("Could not open local records", error); }
        module = candidate;
    }
    public PyObject call(String name, Object... args) {
        initialize();
        return module.callAttr(name, args);
    }
}
